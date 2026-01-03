"""Deep SQL Agent V3 - SubAgent-based Harness Architecture.

LangChain Deep Agents Harness 패턴을 따르는 SQL 분석 에이전트.
SubAgents (sql-expert, viz-expert)를 사용하여 전문화된 작업 수행.

주요 기능:
- Todo 기반 계획 수립 및 실행
- SubAgents를 통한 전문화된 SQL/시각화 처리
- Human-in-the-Loop (계획 승인, SQL 승인)
- SSE 스트리밍 이벤트
- 세션 상태 관리

Flow:
    User Query
    ↓
    plan_node (계획 수립)
    ↓
    [SSE: plan_created] → 사용자 승인 대기
    ↓
    (계획 승인 후)
    ↓
    execute_node (Todo 순차 실행)
        ├── search_glossary (Main Agent Tool)
        ├── sql-expert SubAgent
        │   └── [SSE: approval_request] → SQL 승인 대기
        └── viz-expert SubAgent
    ↓
    synthesize_node (결과 종합)
    ↓
    [SSE: complete]
"""

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime
from typing import Any, AsyncGenerator, Dict, List, Optional

# SSE 이벤트 간 딜레이 (실시간 UI 업데이트를 위해)
SSE_EVENT_DELAY = 0.1  # 100ms

from langchain_core.messages import HumanMessage, SystemMessage

from app.config import get_settings
from app.utils.langsmith_utils import create_traced_llm

from .state.schema import (
    TodoStatus,
    ApprovalDecision,
    create_deep_initial_state_v3,
)
from .subagents import SubagentDefinition, SubagentResult
from .subagents.sql_expert_v2 import run_sql_expert_v2
from .subagents.viz_expert_v2 import run_viz_expert_v2
from .tools.search_glossary import SearchGlossaryTool

logger = logging.getLogger(__name__)


# =============================================================================
# Configuration
# =============================================================================

class DeepAgentV3Config:
    """Deep Agent V3 설정."""

    def __init__(
        self,
        model: str = "gpt-4o",
        require_plan_approval: bool = True,
        require_sql_approval: bool = True,
        auto_approve_safe_sql: bool = False,
        datasource_type: str = "postgresql",
        max_todos: int = 10,
        timeout_seconds: int = 120,
    ):
        self.model = model
        self.require_plan_approval = require_plan_approval
        self.require_sql_approval = require_sql_approval
        self.auto_approve_safe_sql = auto_approve_safe_sql
        self.datasource_type = datasource_type
        self.max_todos = max_todos
        self.timeout_seconds = timeout_seconds


# =============================================================================
# SSE Event Helpers
# =============================================================================

def _format_sse(data: Dict[str, Any]) -> str:
    """Format SSE event."""
    return f"data: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _create_event(event_type: str, **kwargs) -> Dict[str, Any]:
    """Create SSE event data."""
    return {
        "type": event_type,
        "timestamp": datetime.now().isoformat(),
        **kwargs
    }


# =============================================================================
# Planning Node
# =============================================================================

PLANNING_SYSTEM_PROMPT = """당신은 SQL 분석 계획을 수립하는 AI 어시스턴트입니다.
사용자의 질문을 분석하고 실행 계획(Todo 리스트)을 생성합니다.

## 작업 유형
1. search_glossary: 도메인 용어 검색 (RTF, PSI, OEE 등)
2. sql_query: SQL 생성 및 실행
3. visualize: 결과 시각화

## 계획 수립 규칙
1. 항상 search_glossary를 먼저 수행하여 도메인 컨텍스트 획득
2. sql_query로 데이터 조회
3. 시각화가 필요하면 visualize 추가

## 응답 형식
JSON 배열로 Todo 항목을 반환하세요:
```json
[
    {"id": "todo_1", "description": "도메인 용어 검색", "tool": "search_glossary"},
    {"id": "todo_2", "description": "SQL 생성 및 실행", "tool": "sql_query"},
    {"id": "todo_3", "description": "결과 시각화", "tool": "visualize"}
]
```

시각화가 필요 없는 경우 visualize 항목은 생략하세요.
"""


async def plan_tasks_node(state: Dict[str, Any], config: DeepAgentV3Config) -> Dict[str, Any]:
    """계획 수립 노드.

    사용자 질문을 분석하여 Todo 리스트를 생성합니다.
    """
    user_query = state.get("user_query", "")
    logger.info(f"[PlanNode] Planning for: {user_query[:50]}...")

    try:
        llm = create_traced_llm(
            model=config.model,
            temperature=0,
            node_name="plan_tasks_node",
            tags=["planning"],
            metadata={
                "query_length": len(user_query),
            }
        )

        messages = [
            SystemMessage(content=PLANNING_SYSTEM_PROMPT),
            HumanMessage(content=f"다음 질문에 대한 실행 계획을 수립하세요:\n{user_query}")
        ]

        response = await llm.ainvoke(messages)
        content = response.content.strip()

        # Parse JSON from response
        todos = _parse_todos_from_response(content, user_query)

        # Create plan summary
        current_plan = f"총 {len(todos)}개 작업 계획됨: " + ", ".join(
            [t.get("description", "") for t in todos[:3]]
        )
        if len(todos) > 3:
            current_plan += "..."

        logger.info(f"[PlanNode] Created {len(todos)} todos")

        return {
            "todos": todos,
            "current_plan": current_plan,
            "plan_approved": False,
        }

    except Exception as e:
        logger.error(f"[PlanNode] Error: {e}", exc_info=True)
        # Fallback: 기본 계획 생성
        todos = _create_default_todos(user_query)
        return {
            "todos": todos,
            "current_plan": "기본 계획: 용어 검색 → SQL 실행 → 시각화",
            "plan_approved": False,
        }


def _parse_todos_from_response(content: str, user_query: str) -> List[Dict[str, Any]]:
    """LLM 응답에서 Todo 리스트 파싱."""
    try:
        # Find JSON array in response
        start_idx = content.find("[")
        end_idx = content.rfind("]") + 1
        if start_idx >= 0 and end_idx > start_idx:
            json_str = content[start_idx:end_idx]
            raw_todos = json.loads(json_str)

            todos = []
            for i, item in enumerate(raw_todos):
                todo = {
                    "id": item.get("id", f"todo_{i+1}"),
                    "description": item.get("description", ""),
                    "status": TodoStatus.PENDING.value,
                    "created_at": datetime.now().isoformat(),
                    "completed_at": None,
                    "metadata": {
                        "tool": item.get("tool", ""),
                        "user_query": user_query,
                    }
                }
                todos.append(todo)
            return todos
    except json.JSONDecodeError:
        pass

    return _create_default_todos(user_query)


def _create_default_todos(user_query: str) -> List[Dict[str, Any]]:
    """기본 Todo 리스트 생성."""
    now = datetime.now().isoformat()
    return [
        {
            "id": "todo_1",
            "description": "도메인 용어 및 관련 테이블 검색",
            "status": TodoStatus.PENDING.value,
            "created_at": now,
            "completed_at": None,
            "metadata": {"tool": "search_glossary", "user_query": user_query}
        },
        {
            "id": "todo_2",
            "description": "SQL 쿼리 생성 및 실행",
            "status": TodoStatus.PENDING.value,
            "created_at": now,
            "completed_at": None,
            "metadata": {"tool": "sql_query", "user_query": user_query}
        },
        {
            "id": "todo_3",
            "description": "결과 시각화",
            "status": TodoStatus.PENDING.value,
            "created_at": now,
            "completed_at": None,
            "metadata": {"tool": "visualize", "user_query": user_query}
        },
    ]


# =============================================================================
# Execute Node
# =============================================================================

async def execute_todos_node(
    state: Dict[str, Any],
    config: DeepAgentV3Config,
    target_id: Optional[str] = None
) -> AsyncGenerator[Dict[str, Any], None]:
    """Todo 실행 노드 (Generator).

    각 Todo를 순차적으로 실행하고 SSE 이벤트를 yield합니다.
    sql_query Todo에서는 승인을 위해 중단될 수 있습니다.
    """
    todos = state.get("todos", [])
    current_index = state.get("current_todo_index", 0)
    user_query = state.get("user_query", "")

    # 시간 추적을 위한 변수
    execution_start_time = state.get("execution_start_time") or time.time()
    state["execution_start_time"] = execution_start_time

    domain_context = None
    sql_result = None

    while current_index < len(todos):
        todo = todos[current_index]
        tool_name = todo.get("metadata", {}).get("tool", "")
        todo_id = todo.get("id", f"todo_{current_index}")

        # 각 Todo 시작 시간 기록
        todo_start_time = time.time()
        total_elapsed = round(todo_start_time - execution_start_time, 1)

        # Update todo status to in_progress
        todos[current_index]["status"] = TodoStatus.IN_PROGRESS.value

        yield _create_event(
            "todo_update",
            todo_id=todo_id,
            status="in_progress",
            message=f"실행 중: {todo.get('description', '')}",
            elapsed_seconds=0,  # 시작 시점
            total_elapsed_seconds=total_elapsed,
        )
        await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

        try:
            if tool_name == "search_glossary":
                # Main Agent Tool: Search Glossary
                yield _create_event("subagent_start", subagent="main", tool="search_glossary")
                await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

                glossary_tool = SearchGlossaryTool(target_id=target_id)
                result = await glossary_tool.execute(user_query)
                domain_context = result.get("domain_context", "")

                state["glossary_result"] = result

                yield _create_event("subagent_complete", subagent="main", tool="search_glossary")
                await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

            elif tool_name == "sql_query":
                # SubAgent: SQL Expert V2
                yield _create_event("subagent_start", subagent="sql-expert", tool="sql_query")
                await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

                # Execute SQL Expert V2 (LLM 2회: query_generate + result_evaluate)
                sql_result = await run_sql_expert_v2(
                    question=user_query,
                    domain_context=domain_context,
                    target_id=target_id,
                    session_id=state.get("session_id"),
                    llm_model=config.model,
                )

                state["sql_result"] = sql_result

                # SQL 승인이 필요하고 SQL이 생성된 경우, 결과와 함께 승인 요청
                if config.require_sql_approval and sql_result.get("sql"):
                    # IMPORTANT: 상태를 yield 전에 설정해야 호출자가 체크할 수 있음
                    state["current_todo_index"] = current_index
                    state["interrupted"] = True
                    state["interrupt_reason"] = "sql_approval"
                    state["domain_context"] = domain_context

                    yield _create_event(
                        "approval_request",
                        tool="sql_query",
                        message="생성된 SQL을 확인하고 결과를 사용하시겠습니까?",
                        allowed_decisions=["approve", "reject"],
                        details={
                            "question": user_query,
                            "domain_context": domain_context,
                        },
                        sql=sql_result.get("sql", ""),
                        preview_result={
                            "row_count": sql_result.get("row_count", 0),
                            "columns": sql_result.get("columns", []),
                            "success": sql_result.get("success", False),
                        },
                        current_todo=todo,
                    )
                    return

                yield _create_event("subagent_complete", subagent="sql-expert", tool="sql_query")
                await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

            elif tool_name == "visualize":
                # SubAgent: Viz Expert V2
                if sql_result and sql_result.get("success") and sql_result.get("data"):
                    yield _create_event("subagent_start", subagent="viz-expert", tool="visualize")
                    await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

                    # Execute Viz Expert V2 (LLM 2회: chart_recommend + title_generate)
                    viz_result = await run_viz_expert_v2(
                        user_query=user_query,  # LLM이 그룹핑 결정에 사용
                        data=sql_result.get("data", []),
                        columns=sql_result.get("columns", []),
                        user_preference=state.get("user_preference"),
                        llm_model=config.model,
                    )

                    state["viz_result"] = viz_result

                    yield _create_event("subagent_complete", subagent="viz-expert", tool="visualize")
                    await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이
                else:
                    # Skip visualization if no data
                    todos[current_index]["status"] = TodoStatus.COMPLETED.value
                    todos[current_index]["metadata"]["skipped"] = True

            # Mark todo as completed
            todos[current_index]["status"] = TodoStatus.COMPLETED.value
            todos[current_index]["completed_at"] = datetime.now().isoformat()

            # 완료 시간 계산
            todo_elapsed = round(time.time() - todo_start_time, 1)
            total_elapsed = round(time.time() - execution_start_time, 1)

            yield _create_event(
                "todo_update",
                todo_id=todo_id,
                status="completed",
                message=f"완료: {todo.get('description', '')}",
                elapsed_seconds=todo_elapsed,
                total_elapsed_seconds=total_elapsed,
            )
            await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

        except Exception as e:
            logger.error(f"[ExecuteNode] Error in {tool_name}: {e}", exc_info=True)
            todos[current_index]["status"] = TodoStatus.COMPLETED.value
            todos[current_index]["metadata"]["error"] = str(e)

            # 오류 발생 시간 계산
            todo_elapsed = round(time.time() - todo_start_time, 1)
            total_elapsed = round(time.time() - execution_start_time, 1)

            yield _create_event(
                "todo_update",
                todo_id=todo_id,
                status="failed",
                message=f"오류: {str(e)}",
                elapsed_seconds=todo_elapsed,
                total_elapsed_seconds=total_elapsed,
            )
            await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

        current_index += 1

    # Update state
    state["todos"] = todos
    state["current_todo_index"] = current_index
    state["interrupted"] = False


# =============================================================================
# Synthesize Node
# =============================================================================

SYNTHESIZE_SYSTEM_PROMPT = """당신은 SQL 분석 결과를 요약하는 AI 어시스턴트입니다.
실행된 SQL 쿼리와 결과를 바탕으로 사용자에게 친절하고 명확한 답변을 제공합니다.

## 응답 형식:
1. 먼저 사용자 질문에 대한 직접적인 답변을 제공
2. 필요시 데이터 요약 또는 인사이트 제공
3. 추가 분석이 필요하면 제안

## 주의사항:
- 결과가 없거나 에러가 발생한 경우 명확히 설명
- 기술적 용어는 가능한 쉽게 풀어서 설명
- 숫자 데이터는 의미 있는 형식으로 포맷 (예: 천 단위 구분)
"""


async def synthesize_results_node(state: Dict[str, Any], config: DeepAgentV3Config) -> Dict[str, Any]:
    """결과 종합 노드.

    모든 SubAgent 결과를 종합하여 최종 응답을 생성합니다.
    """
    user_query = state.get("user_query", "")
    sql_result = state.get("sql_result", {})
    viz_result = state.get("viz_result", {})
    todos = state.get("todos", [])

    logger.info(f"[SynthesizeNode] Creating final response for: {user_query[:50]}")

    try:
        sql_result_for_meta = state.get("sql_result", {})
        llm = create_traced_llm(
            model=config.model,
            temperature=0.3,
            node_name="synthesize_results_node",
            tags=["synthesize"],
            metadata={
                "sql_success": sql_result_for_meta.get("success", False),
                "row_count": sql_result_for_meta.get("row_count", 0),
                "has_visualization": bool(viz_result.get("chart_type")),
            }
        )

        # Build context
        context_parts = [f"## 사용자 질문\n{user_query}"]

        if sql_result.get("sql"):
            context_parts.append(f"\n## 실행된 SQL\n```sql\n{sql_result['sql']}\n```")

        if sql_result.get("success"):
            row_count = sql_result.get("row_count", 0)
            context_parts.append(f"\n## 쿼리 결과\n- 총 {row_count}개 행 조회됨")

            if sql_result.get("data"):
                sample = sql_result["data"][:3]
                context_parts.append(f"- 샘플 데이터:\n{json.dumps(sample, ensure_ascii=False, indent=2)}")
        else:
            error = sql_result.get("error", "알 수 없는 오류")
            context_parts.append(f"\n## 쿼리 결과\n- 오류 발생: {error}")

        if viz_result.get("chart_type"):
            context_parts.append(f"\n## 시각화\n- 차트 유형: {viz_result['chart_type']}")

        context = "\n".join(context_parts)

        messages = [
            SystemMessage(content=SYNTHESIZE_SYSTEM_PROMPT),
            HumanMessage(content=f"다음 정보를 바탕으로 사용자에게 답변하세요:\n{context}")
        ]

        response = await llm.ainvoke(messages)
        final_response = response.content.strip()

        return {
            "final_response": final_response,
            "response": final_response,  # 호환성
        }

    except Exception as e:
        logger.error(f"[SynthesizeNode] Error: {e}", exc_info=True)

        # Fallback response
        if sql_result.get("success"):
            row_count = sql_result.get("row_count", 0)
            return {
                "final_response": f"쿼리가 성공적으로 실행되어 {row_count}개의 결과를 조회했습니다.",
                "response": f"쿼리가 성공적으로 실행되어 {row_count}개의 결과를 조회했습니다.",
            }
        else:
            return {
                "final_response": "요청을 처리하는 중 오류가 발생했습니다.",
                "response": "요청을 처리하는 중 오류가 발생했습니다.",
                "error": str(e),
            }


# =============================================================================
# Main Agent Runner
# =============================================================================

# File-based state storage for resuming after approval (survives server restarts)
import tempfile
import pickle
from pathlib import Path

_SESSIONS_DIR = Path(tempfile.gettempdir()) / "apslens_deep_sessions"
_SESSIONS_DIR.mkdir(exist_ok=True)


def _save_pending_state(thread_id: str, state: Dict[str, Any]) -> None:
    """Save state to file."""
    try:
        _SESSIONS_DIR.mkdir(exist_ok=True)  # Ensure directory exists
        file_path = _SESSIONS_DIR / f"{thread_id}.pkl"
        print(f"[SessionStore] Saving state to {file_path}...")
        with open(file_path, "wb") as f:
            pickle.dump(state, f)
        # Verify file was created
        if file_path.exists():
            size = file_path.stat().st_size
            print(f"[SessionStore] ✓ Saved state to {file_path} (size: {size} bytes)")
            logger.info(f"[SessionStore] Saved state to {file_path} (size: {size} bytes)")
        else:
            print(f"[SessionStore] ✗ File not created: {file_path}")
            logger.error(f"[SessionStore] File not created: {file_path}")
    except Exception as e:
        print(f"[SessionStore] ✗ Error saving state: {e}")
        logger.error(f"[SessionStore] Error saving state: {e}", exc_info=True)


def _load_pending_state(thread_id: str) -> Optional[Dict[str, Any]]:
    """Load and remove state from file."""
    file_path = _SESSIONS_DIR / f"{thread_id}.pkl"
    dir_contents = list(_SESSIONS_DIR.glob('*.pkl'))
    print(f"[SessionStore] Looking for file: {file_path}")
    print(f"[SessionStore] Directory contents: {[f.name for f in dir_contents]}")
    if not file_path.exists():
        print(f"[SessionStore] ✗ State file not found: {file_path}")
        return None
    try:
        with open(file_path, "rb") as f:
            state = pickle.load(f)
        file_path.unlink()  # Remove after loading
        print(f"[SessionStore] ✓ Loaded and removed state from {file_path}")
        return state
    except Exception as e:
        print(f"[SessionStore] ✗ Error loading state: {e}")
        logger.error(f"[SessionStore] Error loading state: {e}", exc_info=True)
        return None


def _list_pending_states() -> list:
    """List all pending state thread IDs."""
    return [f.stem for f in _SESSIONS_DIR.glob("*.pkl")]


# Legacy in-memory storage (kept for backwards compatibility)
_pending_states: Dict[str, Dict[str, Any]] = {}


async def run_deep_agent_v3_stream(
    user_query: str,
    session_id: Optional[str] = None,
    target_id: Optional[str] = None,
    llm_model: str = "gpt-4o",
    require_plan_approval: bool = True,
    require_sql_approval: bool = True,
) -> AsyncGenerator[str, None]:
    """Deep Agent V3 실행 (SSE 스트리밍).

    Args:
        user_query: 사용자 질문
        session_id: 세션 ID
        target_id: 대상 데이터베이스 ID
        llm_model: 사용할 LLM 모델
        require_plan_approval: 계획 승인 필요 여부
        require_sql_approval: SQL 승인 필요 여부

    Yields:
        SSE 형식의 이벤트 문자열
    """
    thread_id = session_id or str(uuid.uuid4())

    config = DeepAgentV3Config(
        model=llm_model,
        require_plan_approval=require_plan_approval,
        require_sql_approval=require_sql_approval,
    )

    # Initialize state
    state = create_deep_initial_state_v3(
        user_query=user_query,
        session_id=session_id,
        target_id=target_id,
        llm_model=llm_model,
    )

    logger.info(f"[DeepAgentV3] Starting for: {user_query[:50]}...")

    try:
        # Start event
        yield _format_sse(_create_event(
            "start",
            thread_id=thread_id,
            query=user_query,
        ))

        # Phase 1: Planning
        yield _format_sse(_create_event("step_update", node="plan", status="running"))

        plan_result = await plan_tasks_node(state, config)
        state.update(plan_result)

        yield _format_sse(_create_event("step_update", node="plan", status="completed"))

        # Send plan for approval
        yield _format_sse(_create_event(
            "plan_created",
            todos=state["todos"],
            current_plan=state["current_plan"],
            require_approval=require_plan_approval,
        ))

        if require_plan_approval:
            # Save state to file and wait for approval
            print(f"[DeepAgentV3] require_plan_approval=True, saving state for thread_id={thread_id}")
            _save_pending_state(thread_id, state)
            logger.info(f"[PlanApproval] State saved for thread_id={thread_id}")
            yield _format_sse(_create_event(
                "waiting_approval",
                approval_type="plan",
                thread_id=thread_id,
            ))
            return
        else:
            print(f"[DeepAgentV3] require_plan_approval=False, skipping plan approval")

        # Phase 2: Execution (if no plan approval required)
        yield _format_sse(_create_event("step_update", node="execute", status="running"))

        async for event in execute_todos_node(state, config, target_id):
            yield _format_sse(event)

            # Check if interrupted for SQL approval (상태는 yield 전에 설정됨)
            if state.get("interrupted"):
                print(f"[DeepAgentV3] Interrupted for SQL approval, saving state...")
                _save_pending_state(thread_id, state)
                yield _format_sse(_create_event(
                    "waiting_approval",
                    approval_type="sql",
                    thread_id=thread_id,
                ))
                return

        # 루프 종료 후에도 한번 더 체크 (제너레이터가 return으로 끝났을 경우)
        if state.get("interrupted"):
            print(f"[DeepAgentV3] Post-loop: Interrupted for approval, saving state...")
            _save_pending_state(thread_id, state)
            yield _format_sse(_create_event(
                "waiting_approval",
                approval_type=state.get("interrupt_reason", "sql").replace("_approval", ""),
                thread_id=thread_id,
            ))
            return

        yield _format_sse(_create_event("step_update", node="execute", status="completed"))

        # Phase 3: Synthesis
        yield _format_sse(_create_event("step_update", node="synthesize", status="running"))

        synth_result = await synthesize_results_node(state, config)
        state.update(synth_result)

        yield _format_sse(_create_event("step_update", node="synthesize", status="completed"))

        # Complete event
        yield _format_sse(_create_event(
            "complete",
            response=state.get("final_response", ""),
            sql=state.get("sql_result", {}).get("sql", ""),
            result=state.get("sql_result", {}),
            visualization=state.get("viz_result", {}),
        ))

    except Exception as e:
        logger.error(f"[DeepAgentV3] Error: {e}", exc_info=True)
        yield _format_sse(_create_event("error", error=str(e)))


async def resume_deep_agent_v3(
    thread_id: str,
    approval_type: str,
    decision: str,
    edited_sql: Optional[str] = None,
    feedback: Optional[str] = None,
    target_id: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """승인 후 Deep Agent V3 재개.

    Args:
        thread_id: 스레드 ID
        approval_type: 승인 유형 (plan, sql)
        decision: 결정 (approve, edit, reject)
        edited_sql: 수정된 SQL (edit인 경우)
        feedback: 피드백 (reject인 경우)
        target_id: 대상 데이터베이스 ID

    Yields:
        SSE 형식의 이벤트 문자열
    """
    logger.info(f"[ResumeAgent] Looking for thread_id={thread_id}, available sessions={_list_pending_states()}")
    state = _load_pending_state(thread_id)
    if not state:
        logger.error(f"[ResumeAgent] Session not found! thread_id={thread_id}")
        yield _format_sse(_create_event("error", error=f"세션을 찾을 수 없습니다. (thread_id={thread_id})"))
        return
    logger.info(f"[ResumeAgent] Session loaded for thread_id={thread_id}")

    config = DeepAgentV3Config(
        model=state.get("llm_model", "gpt-4o"),
        require_plan_approval=False,  # Already approved
        require_sql_approval=True,
    )

    user_query = state.get("user_query", "")

    try:
        if approval_type == "plan":
            if decision == "reject":
                yield _format_sse(_create_event(
                    "complete",
                    response="계획이 거부되었습니다.",
                    rejected=True,
                ))
                return

            if decision == "edit" and feedback:
                # Re-plan with feedback
                state["plan_feedback"] = feedback
                yield _format_sse(_create_event("step_update", node="plan", status="running"))
                plan_result = await plan_tasks_node(state, config)
                state.update(plan_result)
                yield _format_sse(_create_event("step_update", node="plan", status="completed"))
                yield _format_sse(_create_event(
                    "plan_created",
                    todos=state["todos"],
                    current_plan=state["current_plan"],
                ))

            # Continue with execution
            state["plan_approved"] = True

        elif approval_type == "sql":
            if decision == "reject":
                yield _format_sse(_create_event(
                    "complete",
                    response="SQL 실행이 거부되었습니다.",
                    rejected=True,
                ))
                return

            # Execute SQL Expert V2 with approval
            yield _format_sse(_create_event("subagent_start", subagent="sql-expert", tool="sql_query"))

            domain_context = state.get("domain_context", "")

            # SQL Expert V2 호출 (승인 후 재실행)
            # Note: edited_sql은 현재 V2에서 지원하지 않음 (향후 기능)
            sql_result = await run_sql_expert_v2(
                question=user_query,
                domain_context=domain_context,
                target_id=target_id,
                session_id=state.get("session_id"),
                llm_model=state.get("llm_model", "gpt-4o"),
            )

            state["sql_result"] = sql_result

            yield _format_sse(_create_event("subagent_complete", subagent="sql-expert", tool="sql_query"))

            # Mark current todo as completed
            todos = state.get("todos", [])
            current_index = state.get("current_todo_index", 0)
            execution_start_time = state.get("execution_start_time", time.time())
            if current_index < len(todos):
                todos[current_index]["status"] = TodoStatus.COMPLETED.value
                todos[current_index]["completed_at"] = datetime.now().isoformat()
                # SQL 승인 후 완료 시 시간 계산 (승인 대기 시간 제외)
                total_elapsed = round(time.time() - execution_start_time, 1)
                yield _format_sse(_create_event(
                    "todo_update",
                    todo_id=todos[current_index]["id"],
                    status="completed",
                    elapsed_seconds=0,  # 승인 후 즉시 완료되므로 0
                    total_elapsed_seconds=total_elapsed,
                ))
                await asyncio.sleep(SSE_EVENT_DELAY)  # UI 업데이트를 위한 딜레이

            state["current_todo_index"] = current_index + 1
            state["interrupted"] = False

        # Continue execution
        yield _format_sse(_create_event("step_update", node="execute", status="running"))

        async for event in execute_todos_node(state, config, target_id):
            yield _format_sse(event)

            if state.get("interrupted"):
                _save_pending_state(thread_id, state)
                yield _format_sse(_create_event(
                    "waiting_approval",
                    approval_type="sql",
                    thread_id=thread_id,
                ))
                return

        yield _format_sse(_create_event("step_update", node="execute", status="completed"))

        # Synthesis
        yield _format_sse(_create_event("step_update", node="synthesize", status="running"))

        synth_result = await synthesize_results_node(state, config)
        state.update(synth_result)

        yield _format_sse(_create_event("step_update", node="synthesize", status="completed"))

        # Complete
        yield _format_sse(_create_event(
            "complete",
            response=state.get("final_response", ""),
            sql=state.get("sql_result", {}).get("sql", ""),
            result=state.get("sql_result", {}),
            visualization=state.get("viz_result", {}),
        ))

    except Exception as e:
        logger.error(f"[DeepAgentV3] Resume error: {e}", exc_info=True)
        yield _format_sse(_create_event("error", error=str(e)))


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "DeepAgentV3Config",
    "run_deep_agent_v3_stream",
    "resume_deep_agent_v3",
    "plan_tasks_node",
    "execute_todos_node",
    "synthesize_results_node",
]
