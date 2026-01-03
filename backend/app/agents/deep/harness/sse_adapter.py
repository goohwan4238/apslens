"""SSE Event Adapter for Deep Agent V4.

deepagents의 이벤트를 V3 호환 SSE 이벤트로 변환합니다.
프론트엔드 변경을 최소화하기 위해 기존 이벤트 형식 유지.

이벤트 매핑:
- write_todos 출력 → plan_created
- __interrupt__ (write_todos) → waiting_approval (type=plan)
- task() 호출 → subagent_start
- sql_query 출력 → sql_result
- __interrupt__ (sql_query) → approval_request (type=sql)
- visualize 출력 → viz_result
- 스트림 종료 → complete
"""

import json
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)


# =============================================================================
# SSE Event Types (V3 Compatible)
# =============================================================================

class SSEEventType(str, Enum):
    """SSE event types compatible with V3."""

    # Session events
    START = "start"
    COMPLETE = "complete"
    ERROR = "error"

    # Planning events
    PLAN_CREATED = "plan_created"
    PLAN_APPROVED = "plan_approved"
    TODO_UPDATE = "todo_update"

    # Approval events
    WAITING_APPROVAL = "waiting_approval"
    APPROVAL_REQUEST = "approval_request"
    APPROVED = "approved"
    REJECTED = "rejected"

    # SubAgent events
    SUBAGENT_START = "subagent_start"
    SUBAGENT_COMPLETE = "subagent_complete"

    # Result events
    SQL_RESULT = "sql_result"
    VIZ_RESULT = "viz_result"

    # Streaming events
    TOKEN = "token"
    THINKING = "thinking"

    # Progress events
    STEP_UPDATE = "step_update"


# =============================================================================
# SSE Event Data Classes
# =============================================================================

@dataclass
class SSEEvent:
    """SSE event data structure."""

    type: SSEEventType
    data: Dict[str, Any] = field(default_factory=dict)
    id: Optional[str] = None

    def to_sse(self) -> str:
        """Convert to SSE format string."""
        lines = []

        if self.id:
            lines.append(f"id: {self.id}")

        lines.append(f"event: {self.type.value}")

        # Include type in data for frontend compatibility
        data_with_type = {"type": self.type.value, **self.data}
        lines.append(f"data: {json.dumps(data_with_type, ensure_ascii=False, default=str)}")
        lines.append("")  # Empty line to end the event

        return "\n".join(lines)


# =============================================================================
# SSE Adapter
# =============================================================================

class SSEAdapter:
    """Adapts deepagents events to V3 SSE format.

    Tracks state during streaming to properly map events.
    """

    def __init__(self, thread_id: str, session_id: Optional[str] = None):
        """Initialize SSE adapter.

        Args:
            thread_id: Thread ID for the conversation
            session_id: Optional session ID
        """
        self.thread_id = thread_id
        self.session_id = session_id or thread_id

        # State tracking
        self.is_interrupted = False
        self.interrupt_type: Optional[str] = None
        self.interrupt_data: Dict[str, Any] = {}

        self.current_subagent: Optional[str] = None
        self.todos: List[Dict[str, Any]] = []

        self.sql_result: Optional[Dict[str, Any]] = None
        self.viz_result: Optional[Dict[str, Any]] = None

        self._event_count = 0

        # Time tracking
        self._start_time = time.time()
        self._current_todo_index = 0
        self._todo_start_times: Dict[str, float] = {}

        # Execution log (key items from each agent)
        self.execution_log: List[Dict[str, Any]] = []

    def _next_event_id(self) -> str:
        """Generate next event ID."""
        self._event_count += 1
        return f"{self.thread_id}-{self._event_count}"

    def _get_total_elapsed(self) -> float:
        """Get total elapsed time since start."""
        return round(time.time() - self._start_time, 2)

    def _start_todo(self, todo_id: str) -> None:
        """Mark a todo as started and record start time."""
        self._todo_start_times[todo_id] = time.time()

    def _complete_todo(self, todo_id: str) -> float:
        """Mark a todo as completed and return elapsed seconds."""
        start_time = self._todo_start_times.get(todo_id)
        if start_time:
            elapsed = round(time.time() - start_time, 2)
            del self._todo_start_times[todo_id]
            return elapsed
        return 0.0

    def _get_next_pending_todo(self) -> Optional[Dict[str, Any]]:
        """Get the next pending todo item."""
        for todo in self.todos:
            if todo.get("status") == "pending":
                return todo
        return None

    def _get_in_progress_todo(self) -> Optional[Dict[str, Any]]:
        """Get the currently in-progress todo item."""
        for todo in self.todos:
            if todo.get("status") == "in_progress":
                return todo
        return None

    def _emit_todo_update(
        self,
        todo_id: str,
        status: str,
        message: Optional[str] = None,
        elapsed_seconds: Optional[float] = None,
    ) -> SSEEvent:
        """Create a TODO_UPDATE event."""
        total_elapsed = self._get_total_elapsed()

        # Update internal todo state (including elapsed times and message)
        for todo in self.todos:
            if todo.get("id") == todo_id:
                todo["status"] = status
                todo["total_elapsed_seconds"] = total_elapsed
                if elapsed_seconds is not None:
                    todo["elapsed_seconds"] = elapsed_seconds
                if message:
                    if "metadata" not in todo:
                        todo["metadata"] = {}
                    todo["metadata"]["lastMessage"] = message
                break

        data = {
            "todo_id": todo_id,
            "status": status,
            "total_elapsed_seconds": total_elapsed,
        }
        if message:
            data["message"] = message
        if elapsed_seconds is not None:
            data["elapsed_seconds"] = elapsed_seconds

        return SSEEvent(
            type=SSEEventType.TODO_UPDATE,
            data=data,
            id=self._next_event_id(),
        )

    def _add_log_entry(
        self,
        source: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Add an entry to the execution log."""
        entry = {
            "timestamp": self._get_total_elapsed(),
            "source": source,
            "message": message,
        }
        if details:
            entry["details"] = details
        self.execution_log.append(entry)

    def adapt_event(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Adapt a deepagents event to SSE events.

        Args:
            event: Raw event from deepagents agent.astream()

        Returns:
            List of SSE events (may be empty, one, or multiple)
        """
        events: List[SSEEvent] = []

        # deepagents events have node names as keys
        # e.g., {'model': {...}}, {'tools': {...}}, {'__interrupt__': {...}}

        for node_name, node_output in event.items():
            if node_name == "__interrupt__":
                events.extend(self._handle_interrupt_v2(node_output))

            elif node_name == "model":
                events.extend(self._handle_model_output(node_output))

            elif node_name == "tools":
                events.extend(self._handle_tools_output(node_output))

            elif "Middleware" in node_name:
                # Skip middleware events
                continue

            elif node_name == "task":
                events.extend(self._handle_task_output(node_output))

        return events

    def _handle_model_output(self, output: Dict[str, Any]) -> List[SSEEvent]:
        """Handle model node output."""
        events = []

        if not output:
            return events

        messages = output.get("messages", [])
        for msg in messages:
            # Check if it's an AIMessage with content
            if hasattr(msg, "content") and msg.content:
                # Final response being generated - synthesizing phase
                if not hasattr(msg, "tool_calls") or not msg.tool_calls:
                    events.append(SSEEvent(
                        type=SSEEventType.STEP_UPDATE,
                        data={
                            "node": "synthesize",
                            "status": "running",
                            "message": "결과 종합 중...",
                        },
                        id=self._next_event_id(),
                    ))

                events.append(SSEEvent(
                    type=SSEEventType.TOKEN,
                    data={"content": msg.content},
                    id=self._next_event_id(),
                ))

            # Check for tool calls
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                for tool_call in msg.tool_calls:
                    tool_name = tool_call.get("name", "")
                    tool_args = tool_call.get("args", {})

                    # Emit SUBAGENT_START for task tool calls
                    if tool_name == "task":
                        subagent_type = tool_args.get("subagent_type", "unknown")
                        self.current_subagent = subagent_type
                        logger.info(f"[SSEAdapter] task tool called: {subagent_type}, current_index: {self._current_todo_index}, todos count: {len(self.todos)}")

                        # 현재 인덱스의 todo를 in_progress로 마킹
                        if self._current_todo_index < len(self.todos):
                            current_todo = self.todos[self._current_todo_index]
                            todo_id = current_todo.get("id", "")
                            logger.info(f"[SSEAdapter] Starting todo: {todo_id}, desc: {current_todo.get('description', '')[:30]}")
                            self._start_todo(todo_id)
                            events.append(self._emit_todo_update(
                                todo_id=todo_id,
                                status="in_progress",
                            ))
                            self._add_log_entry(
                                source=subagent_type,
                                message="작업 시작",
                                details={"todo_id": todo_id},
                            )

                        # Emit step_update for execute phase
                        events.append(SSEEvent(
                            type=SSEEventType.STEP_UPDATE,
                            data={
                                "node": "execute",
                                "status": "running",
                                "message": f"{subagent_type} 실행 중...",
                            },
                            id=self._next_event_id(),
                        ))

                        events.append(SSEEvent(
                            type=SSEEventType.SUBAGENT_START,
                            data={
                                "subagent": subagent_type,
                                "tool": subagent_type,
                                "message": f"{subagent_type} 작업 시작...",
                            },
                            id=self._next_event_id(),
                        ))

                    elif tool_name == "write_todos":
                        # ⭐ Capture todos from tool_call arguments (before interrupt)
                        raw_todos = tool_args.get("todos", [])
                        plan_summary = tool_args.get("plan_summary", "")

                        logger.info(f"[SSEAdapter] write_todos tool_call: {len(raw_todos)} todos, plan: {plan_summary}")

                        # Normalize todos (content 또는 description 필드 사용)
                        # 모든 상태를 pending으로 초기화 (LLM이 설정한 status 무시)
                        normalized_todos = []
                        for i, todo in enumerate(raw_todos):
                            if isinstance(todo, dict):
                                # content 또는 description 필드 사용 (LLM은 content로 보냄)
                                desc = todo.get("content") or todo.get("description") or f"Task {i+1}"
                                normalized_todos.append({
                                    "id": f"todo_{i+1}",  # 항상 순차적 ID 사용
                                    "description": desc,
                                    "status": "pending",  # 항상 pending으로 시작
                                    "metadata": {},
                                })
                            elif isinstance(todo, str):
                                normalized_todos.append({
                                    "id": f"todo_{i+1}",
                                    "description": todo,
                                    "status": "pending",
                                    "metadata": {},
                                })

                        # 현재 todo 인덱스 초기화
                        self._current_todo_index = 0

                        self.todos = normalized_todos
                        logger.info(f"[SSEAdapter] todos captured from tool_call: {len(self.todos)} items")

                        # Emit PLAN_CREATED event
                        events.append(SSEEvent(
                            type=SSEEventType.PLAN_CREATED,
                            data={
                                "todos": self.todos,
                                "current_plan": plan_summary,
                            },
                            id=self._next_event_id(),
                        ))

                    elif tool_name == "search_glossary":
                        # Planning phase
                        events.append(SSEEvent(
                            type=SSEEventType.STEP_UPDATE,
                            data={
                                "node": "plan",
                                "status": "running",
                                "message": "도메인 컨텍스트 검색 중...",
                            },
                            id=self._next_event_id(),
                        ))
                        events.append(SSEEvent(
                            type=SSEEventType.THINKING,
                            data={
                                "message": f"도구 호출: {tool_name}",
                                "tool": tool_name,
                                "args": tool_args,
                            },
                            id=self._next_event_id(),
                        ))

                    else:
                        events.append(SSEEvent(
                            type=SSEEventType.THINKING,
                            data={
                                "message": f"도구 호출: {tool_name}",
                                "tool": tool_name,
                                "args": tool_args,
                            },
                            id=self._next_event_id(),
                        ))

        return events

    def _handle_tools_output(self, output: Dict[str, Any]) -> List[SSEEvent]:
        """Handle tools node output."""
        events = []

        if not output:
            return events

        messages = output.get("messages", [])
        for msg in messages:
            # ToolMessage contains tool results
            if hasattr(msg, "name") and hasattr(msg, "content"):
                tool_name = msg.name
                content = msg.content

                # Parse content if it's JSON string
                try:
                    if isinstance(content, str):
                        import json
                        content = json.loads(content)
                except:
                    pass

                if tool_name == "search_glossary":
                    # Plan phase completed
                    events.append(SSEEvent(
                        type=SSEEventType.STEP_UPDATE,
                        data={
                            "node": "plan",
                            "status": "completed",
                            "message": "도메인 컨텍스트 검색 완료",
                        },
                        id=self._next_event_id(),
                    ))
                    events.append(SSEEvent(
                        type=SSEEventType.THINKING,
                        data={
                            "message": "도메인 용어 검색 완료",
                            "result": content if isinstance(content, dict) else {"raw": str(content)[:500]},
                        },
                        id=self._next_event_id(),
                    ))

                elif tool_name == "sql_query":
                    if isinstance(content, dict):
                        self.sql_result = content
                        events.append(SSEEvent(
                            type=SSEEventType.SQL_RESULT,
                            data=content,
                            id=self._next_event_id(),
                        ))

                elif tool_name == "visualize":
                    if isinstance(content, dict):
                        self.viz_result = content
                        events.append(SSEEvent(
                            type=SSEEventType.VIZ_RESULT,
                            data=content,
                            id=self._next_event_id(),
                        ))

                elif tool_name == "write_todos":
                    # write_todos 결과는 이미 tool_call에서 처리했으므로 무시
                    # (tool_call에서 정규화된 todos를 덮어쓰지 않도록)
                    logger.info(f"[SSEAdapter] write_todos tool result received, skipping (already processed in tool_call)")
                    # 이미 todos가 있으면 추가 이벤트 발생하지 않음
                    pass

                elif tool_name == "task":
                    # Task tool completed - emit SUBAGENT_COMPLETE
                    subagent_name = self.current_subagent or "unknown"

                    # 현재 인덱스의 todo를 completed로 마킹
                    if self._current_todo_index < len(self.todos):
                        current_todo = self.todos[self._current_todo_index]
                        todo_id = current_todo.get("id", "")
                        elapsed = self._complete_todo(todo_id)

                        # Extract key result info for log
                        result_summary = None
                        if isinstance(content, dict):
                            if "row_count" in content:
                                result_summary = f"{content.get('row_count', 0)}건 조회"
                            elif "chart_type" in content:
                                result_summary = f"{content.get('chart_type', 'chart')} 생성"

                        logger.info(f"[SSEAdapter] Completing todo: {todo_id}, elapsed: {elapsed}s, result: {result_summary}")

                        events.append(self._emit_todo_update(
                            todo_id=todo_id,
                            status="completed",
                            elapsed_seconds=elapsed,
                        ))
                        self._add_log_entry(
                            source=subagent_name,
                            message="작업 완료",
                            details={
                                "todo_id": todo_id,
                                "elapsed_seconds": elapsed,
                                "result_summary": result_summary,
                            },
                        )

                        # 다음 todo로 인덱스 이동
                        self._current_todo_index += 1
                        logger.info(f"[SSEAdapter] Moving to next todo index: {self._current_todo_index}")

                    # Execute phase step update
                    events.append(SSEEvent(
                        type=SSEEventType.STEP_UPDATE,
                        data={
                            "node": "execute",
                            "status": "completed",
                            "message": f"{subagent_name} 완료",
                        },
                        id=self._next_event_id(),
                    ))

                    events.append(SSEEvent(
                        type=SSEEventType.SUBAGENT_COMPLETE,
                        data={
                            "subagent": subagent_name,
                            "message": f"{subagent_name} 작업 완료",
                        },
                        id=self._next_event_id(),
                    ))
                    self.current_subagent = None

        return events

    def _handle_task_output(self, output: Dict[str, Any]) -> List[SSEEvent]:
        """Handle task (subagent) output."""
        events = []

        if not output:
            return events

        # task output contains subagent results
        subagent_name = output.get("subagent", "unknown")
        result = output.get("result", {})

        events.append(SSEEvent(
            type=SSEEventType.SUBAGENT_COMPLETE,
            data={
                "name": subagent_name,
                "result": result,
            },
            id=self._next_event_id(),
        ))

        return events

    def _handle_interrupt_v2(self, interrupt_info: Any) -> List[SSEEvent]:
        """Handle interrupt events (v2)."""
        events = []
        self.is_interrupted = True

        # Determine interrupt type from info
        if isinstance(interrupt_info, dict):
            tool_name = interrupt_info.get("tool", "")
            self.interrupt_data = interrupt_info
        elif isinstance(interrupt_info, list) and interrupt_info:
            # List of interrupt info
            first = interrupt_info[0]
            tool_name = first.get("tool", "") if isinstance(first, dict) else str(first)
            self.interrupt_data = {"items": interrupt_info}
        else:
            tool_name = str(interrupt_info)
            self.interrupt_data = {"raw": tool_name}

        if "write_todos" in tool_name:
            self.interrupt_type = "plan"
            logger.info(f"[SSEAdapter] interrupt_v2 write_todos: {len(self.todos)} todos available")
            events.append(SSEEvent(
                type=SSEEventType.WAITING_APPROVAL,
                data={
                    "type": "plan",
                    "approval_type": "plan",  # for frontend compatibility
                    "todos": self.todos,
                    "thread_id": self.thread_id,
                    "message": "작업 계획을 검토해주세요.",
                },
                id=self._next_event_id(),
            ))

        elif "sql_query" in tool_name:
            self.interrupt_type = "sql"
            events.append(SSEEvent(
                type=SSEEventType.APPROVAL_REQUEST,
                data={
                    "type": "sql",
                    "message": "SQL 실행을 승인해주세요.",
                    **self.interrupt_data,
                },
                id=self._next_event_id(),
            ))

        else:
            self.interrupt_type = "unknown"
            events.append(SSEEvent(
                type=SSEEventType.WAITING_APPROVAL,
                data={
                    "type": "unknown",
                    "tool": tool_name,
                    "message": "승인이 필요합니다.",
                },
                id=self._next_event_id(),
            ))

        return events

    def _get_event_type(self, event: Dict[str, Any]) -> str:
        """Determine the type of deepagents event (legacy)."""
        # Check for interrupt
        if "__interrupt__" in event or event.get("type") == "interrupt":
            return "interrupt"

        # Check for tool events
        if "tool_call" in event:
            return "tool_start" if event.get("status") == "start" else "tool_end"

        # Check for subagent events
        if "subagent" in event:
            return "subagent_start" if event.get("status") == "start" else "subagent_end"

        # Check for message chunks
        if "content" in event and isinstance(event.get("content"), str):
            return "token"

        if "messages" in event:
            return "message"

        return "unknown"

    def _handle_interrupt(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Handle interrupt events."""
        events = []

        self.is_interrupted = True

        # Determine interrupt type
        interrupt_info = event.get("__interrupt__", event)

        if isinstance(interrupt_info, dict):
            tool_name = interrupt_info.get("tool", "")
            self.interrupt_data = interrupt_info
        else:
            tool_name = str(interrupt_info)
            self.interrupt_data = {"tool": tool_name}

        if "write_todos" in tool_name:
            self.interrupt_type = "plan"
            logger.info(f"[SSEAdapter] interrupt write_todos (legacy): {len(self.todos)} todos available")
            events.append(SSEEvent(
                type=SSEEventType.WAITING_APPROVAL,
                data={
                    "type": "plan",
                    "approval_type": "plan",  # for frontend compatibility
                    "todos": self.todos,
                    "thread_id": self.thread_id,
                    "message": "작업 계획을 검토해주세요.",
                },
                id=self._next_event_id(),
            ))

        elif "sql_query" in tool_name:
            self.interrupt_type = "sql"
            events.append(SSEEvent(
                type=SSEEventType.APPROVAL_REQUEST,
                data={
                    "type": "sql",
                    "sql": self.interrupt_data.get("args", {}).get("question", ""),
                    "domain_context": self.interrupt_data.get("args", {}).get("domain_context"),
                    "message": "SQL 실행을 승인해주세요.",
                },
                id=self._next_event_id(),
            ))

        else:
            self.interrupt_type = "unknown"
            events.append(SSEEvent(
                type=SSEEventType.WAITING_APPROVAL,
                data={
                    "type": "unknown",
                    "tool": tool_name,
                    "message": "승인이 필요합니다.",
                },
                id=self._next_event_id(),
            ))

        return events

    def _handle_tool_start(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Handle tool start events."""
        events = []

        tool_call = event.get("tool_call", {})
        tool_name = tool_call.get("name", "")

        if tool_name == "write_todos":
            events.append(SSEEvent(
                type=SSEEventType.THINKING,
                data={"message": "작업 계획을 수립 중..."},
                id=self._next_event_id(),
            ))

        elif tool_name == "search_glossary":
            events.append(SSEEvent(
                type=SSEEventType.THINKING,
                data={"message": "도메인 용어를 검색 중..."},
                id=self._next_event_id(),
            ))

        return events

    def _handle_tool_end(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Handle tool end events."""
        events = []

        tool_call = event.get("tool_call", {})
        tool_name = tool_call.get("name", "")
        result = event.get("result", {})

        if tool_name == "write_todos":
            # Extract todos from result
            if isinstance(result, dict):
                self.todos = result.get("todos", [])
            elif isinstance(result, list):
                self.todos = result

            events.append(SSEEvent(
                type=SSEEventType.PLAN_CREATED,
                data={"todos": self.todos},
                id=self._next_event_id(),
            ))

        elif tool_name == "sql_query":
            self.sql_result = result if isinstance(result, dict) else {"data": result}
            events.append(SSEEvent(
                type=SSEEventType.SQL_RESULT,
                data=self.sql_result,
                id=self._next_event_id(),
            ))

        elif tool_name == "visualize":
            self.viz_result = result if isinstance(result, dict) else {"config": result}
            events.append(SSEEvent(
                type=SSEEventType.VIZ_RESULT,
                data=self.viz_result,
                id=self._next_event_id(),
            ))

        return events

    def _handle_subagent_start(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Handle subagent start events."""
        subagent_name = event.get("subagent", "unknown")
        self.current_subagent = subagent_name

        return [SSEEvent(
            type=SSEEventType.SUBAGENT_START,
            data={
                "name": subagent_name,
                "message": f"{subagent_name} 작업 시작...",
            },
            id=self._next_event_id(),
        )]

    def _handle_subagent_end(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Handle subagent end events."""
        subagent_name = event.get("subagent", self.current_subagent or "unknown")
        result = event.get("result", {})

        self.current_subagent = None

        return [SSEEvent(
            type=SSEEventType.SUBAGENT_COMPLETE,
            data={
                "name": subagent_name,
                "result": result,
            },
            id=self._next_event_id(),
        )]

    def _handle_message(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Handle message events."""
        # For now, just pass through
        return []

    def _handle_token(self, event: Dict[str, Any]) -> List[SSEEvent]:
        """Handle streaming token events."""
        content = event.get("content", "")

        if content:
            return [SSEEvent(
                type=SSEEventType.TOKEN,
                data={"content": content},
                id=self._next_event_id(),
            )]

        return []

    def get_start_event(self) -> SSEEvent:
        """Get the initial start event."""
        return SSEEvent(
            type=SSEEventType.START,
            data={
                "thread_id": self.thread_id,
                "session_id": self.session_id,
            },
            id=self._next_event_id(),
        )

    def get_complete_event(self) -> SSEEvent:
        """Get the final complete event."""
        logger.info(f"[SSEAdapter] get_complete_event: todos={len(self.todos)}, execution_log={len(self.execution_log)}, elapsed={self._get_total_elapsed()}")
        return SSEEvent(
            type=SSEEventType.COMPLETE,
            data={
                "thread_id": self.thread_id,
                "sql_result": self.sql_result,
                "viz_result": self.viz_result,
                "todos": self.todos,
                "execution_log": self.execution_log,
                "total_elapsed_seconds": self._get_total_elapsed(),
            },
            id=self._next_event_id(),
        )

    def get_error_event(self, error: str) -> SSEEvent:
        """Get an error event."""
        return SSEEvent(
            type=SSEEventType.ERROR,
            data={
                "thread_id": self.thread_id,
                "error": error,
            },
            id=self._next_event_id(),
        )

    def get_interrupt_event(self) -> Optional[SSEEvent]:
        """Get the current interrupt event if any."""
        if not self.is_interrupted:
            return None

        if self.interrupt_type == "plan":
            return SSEEvent(
                type=SSEEventType.WAITING_APPROVAL,
                data={
                    "type": "plan",
                    "todos": self.todos,
                },
                id=self._next_event_id(),
            )

        elif self.interrupt_type == "sql":
            return SSEEvent(
                type=SSEEventType.APPROVAL_REQUEST,
                data={
                    "type": "sql",
                    **self.interrupt_data.get("args", {}),
                },
                id=self._next_event_id(),
            )

        return None


# =============================================================================
# Helper Functions
# =============================================================================

def format_sse(event: Union[SSEEvent, Dict[str, Any]]) -> str:
    """Format event as SSE string.

    Args:
        event: SSEEvent or dict to format

    Returns:
        SSE formatted string
    """
    if isinstance(event, SSEEvent):
        return event.to_sse()

    # Handle dict format
    event_type = event.get("type", "message")
    data = {k: v for k, v in event.items() if k != "type"}

    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "SSEAdapter",
    "SSEEvent",
    "SSEEventType",
    "format_sse",
]
