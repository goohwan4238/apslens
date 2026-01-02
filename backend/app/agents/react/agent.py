"""ReAct SQL Agent implementation using LangGraph.

This module implements a ReAct (Reasoning + Acting) agent for SQL generation
and data analysis, using LangGraph's create_react_agent function.

Reference:
- Lilian Weng: https://lilianweng.github.io/posts/2023-06-23-agent/
- ReAct Paper: https://arxiv.org/abs/2210.03629
"""

import logging
from typing import Any, Dict, List, Optional, AsyncGenerator
from datetime import datetime
import json

from langgraph.prebuilt import create_react_agent
from langchain_openai import ChatOpenAI
from langchain_core.tools import StructuredTool
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

from .prompts import REACT_SYSTEM_PROMPT
from .memory import MemoryManager
from .logger import ReActLogger
from .tools import SearchGlossaryTool, SQLQueryTool, VisualizeTool
from app.config import get_settings

logger = logging.getLogger(__name__)

# Tool name to descriptive action text mapping
TOOL_ACTION_DESCRIPTIONS = {
    "search_glossary": "도메인 지식 검색 중...",
    "sql_query": "SQL 쿼리 생성 및 실행 중...",
    "visualize": "결과 시각화 중...",
}

# Tool name to result prefix mapping
TOOL_OBSERVATION_PREFIXES = {
    "search_glossary": "용어 검색 결과",
    "sql_query": "쿼리 실행 결과",
    "visualize": "차트 생성 결과",
}


class ReActSQLAgent:
    """ReAct-based SQL Agent using LangGraph.

    This agent follows the ReAct pattern:
    1. Thought: Reason about what to do
    2. Action: Call a tool
    3. Observation: Receive tool result
    4. Repeat until Final Answer

    Tools:
    - search_glossary: Search domain terms and related tables
    - sql_query: Generate and execute SQL queries
    - visualize: Create chart configurations
    """

    def __init__(
        self,
        session_id: str,
        llm_model: Optional[str] = None,
        target_id: Optional[str] = None,
        max_iterations: int = 10,
        verbose: bool = True
    ):
        """Initialize ReAct SQL Agent.

        Args:
            session_id: Session identifier for memory management
            llm_model: LLM model to use (default: gpt-4o)
            target_id: Target database identifier
            max_iterations: Maximum ReAct iterations
            verbose: Enable verbose logging
        """
        self.session_id = session_id
        self.target_id = target_id
        self.llm_model = llm_model or "gpt-4o"
        self.max_iterations = max_iterations
        self.verbose = verbose

        # Initialize components
        self.memory = MemoryManager(session_id, target_id)
        self.logger = ReActLogger(session_id)

        # Initialize LLM with API key from settings
        settings = get_settings()
        self.llm = ChatOpenAI(
            model=self.llm_model,
            temperature=0,
            streaming=True,
            api_key=settings.openai_api_key,
            timeout=120,  # 120 seconds timeout for API calls
            max_retries=2,  # Retry on transient failures
        )

        # Initialize tools
        self.tools = self._create_tools()

        # Create ReAct agent using LangGraph
        # LangGraph's create_react_agent returns a compiled StateGraph
        self.agent = create_react_agent(
            model=self.llm,
            tools=self.tools,
            prompt=REACT_SYSTEM_PROMPT  # System prompt for ReAct agent
        )

    def _create_tools(self) -> List[StructuredTool]:
        """Create and return tool instances."""
        return [
            SearchGlossaryTool(self.target_id).as_langchain_tool(),
            SQLQueryTool(self.target_id).as_langchain_tool(),
            VisualizeTool().as_langchain_tool(),
        ]

    async def run(self, user_query: str) -> Dict[str, Any]:
        """Execute ReAct agent for user query.

        Args:
            user_query: User's natural language question

        Returns:
            Dict containing:
            - output: Final answer text
            - sql: Generated SQL (if any)
            - data: Query results (if any)
            - chart_config: Chart configuration (if any)
            - execution_log: Detailed execution log
        """
        # Start logging
        self.logger.log_start(user_query)
        self.memory.clear_current_execution()

        try:
            # Get memory context
            memory_context = await self.memory.get_context()

            # Build messages for the agent
            messages = []
            if memory_context:
                messages.append(SystemMessage(content=f"Previous context:\n{memory_context}"))
            messages.append(HumanMessage(content=user_query))

            # Execute agent (LangGraph style)
            result = await self.agent.ainvoke({
                "messages": messages
            })

            # Extract messages from result
            output_messages = result.get("messages", [])

            # Get the final AI message
            final_output = ""
            for msg in reversed(output_messages):
                if isinstance(msg, AIMessage) and msg.content:
                    final_output = msg.content
                    break

            # Log final answer
            self.logger.log_final_answer(final_output)

            # Save to memory
            await self.memory.save_turn(user_query, {
                "output": final_output,
                "messages": output_messages
            })

            # Format response
            response = self._format_response(output_messages)
            response["output"] = final_output
            response["execution_log"] = self.logger.get_summary()

            return response

        except Exception as e:
            logger.error(f"ReAct agent error: {e}", exc_info=True)
            self.logger.log_error(str(e))
            return {
                "success": False,
                "output": f"오류가 발생했습니다: {str(e)}",
                "error": str(e),
                "execution_log": self.logger.get_summary()
            }

    async def run_stream(
        self,
        user_query: str
    ) -> AsyncGenerator[str, None]:
        """Execute ReAct agent with streaming output.

        Yields SSE-formatted events for real-time updates.

        Args:
            user_query: User's natural language question

        Yields:
            SSE-formatted strings with execution progress
        """
        # Start logging
        self.logger.log_start(user_query)
        self.memory.clear_current_execution()

        # Yield start event
        yield self._format_sse({
            "type": "start",
            "data": {
                "execution_id": self.logger.execution_id,
                "query": user_query
            }
        })

        try:
            # Get memory context
            memory_context = await self.memory.get_context()

            # Build messages for the agent
            messages = []
            if memory_context:
                messages.append(SystemMessage(content=f"Previous context:\n{memory_context}"))
            messages.append(HumanMessage(content=user_query))

            # Stream through agent execution
            step_count = 0
            all_messages = []
            planning_emitted = False  # 첫 번째 thought를 planning으로 표시했는지 추적

            # Configure with longer timeout for tool execution
            config = {"recursion_limit": 25}  # Increase from default 25 to allow more tool calls
            async for event in self.agent.astream(
                {"messages": messages},
                config=config
            ):
                print(f"[ReAct-TRACE] Received event with keys: {list(event.keys())}", flush=True)
                # Process each event
                for node_name, node_data in event.items():
                    if node_name == "__end__":
                        print(f"[ReAct-TRACE] __end__ event received", flush=True)
                        continue

                    step_count += 1
                    node_messages = node_data.get("messages", [])
                    print(f"[ReAct-TRACE] Step {step_count}: node={node_name}, messages_count={len(node_messages)}", flush=True)
                    all_messages.extend(node_messages)

                    # Parse ReAct step details
                    react_step = self._parse_react_step(node_name, node_messages)

                    # 디버그: 파싱 결과 로깅
                    logger.info(f"[ReAct] Step {step_count}: node={node_name}, phase={react_step.get('phase')}, "
                               f"has_thought={bool(react_step.get('thought'))}, planning_emitted={planning_emitted}")
                    if react_step.get("thought"):
                        logger.info(f"[ReAct] Thought preview: {react_step['thought'][:100]}...")

                    # 첫 번째 thought가 있으면 planning step으로 먼저 표시
                    if not planning_emitted and react_step.get("thought"):
                        planning_emitted = True
                        logger.info(f"[ReAct] Emitting planning step with thought")
                        yield self._format_sse({
                            "type": "react_step",
                            "data": {
                                "step_number": 0,
                                "node": "planning",
                                "phase": "planning",
                                "thought": react_step["thought"],
                                "action": None,
                                "tool_name": None,
                                "observation": None,
                                "summary": "처리 계획 수립"
                            }
                        })

                    # Yield ReAct-specific step event
                    yield self._format_sse({
                        "type": "react_step",
                        "data": {
                            "step_number": step_count,
                            "node": node_name,
                            **react_step
                        }
                    })
                    print(f"[ReAct-TRACE] Step {step_count} SSE yielded, waiting for next event...", flush=True)

            print(f"[ReAct-TRACE] Streaming loop completed, total steps: {step_count}", flush=True)

            # Get final output
            final_output = ""
            for msg in reversed(all_messages):
                if isinstance(msg, AIMessage) and msg.content:
                    final_output = msg.content
                    break

            # Save to memory
            await self.memory.save_turn(user_query, {
                "output": final_output,
                "messages": all_messages
            })

            # Format and yield final response
            response = self._format_response(all_messages)
            response["output"] = final_output
            self.logger.log_final_answer(final_output)

            yield self._format_sse({
                "type": "complete",
                "data": response
            })

        except Exception as e:
            logger.error(f"ReAct streaming error: {e}", exc_info=True)
            self.logger.log_error(str(e))

            yield self._format_sse({
                "type": "error",
                "data": {"error": str(e)}
            })

    def _format_response(self, messages: List[Any]) -> Dict[str, Any]:
        """Format agent messages into response structure."""
        response = {
            "success": True,
            "output": "",
            "sql": None,
            "data": None,
            "columns": None,
            "chart_type": None,
            "chart_config": None,
            "row_count": 0
        }

        # Extract tool results from messages
        for msg in messages:
            # Check for tool messages (observations)
            if hasattr(msg, 'tool_calls'):
                for tool_call in msg.tool_calls:
                    tool_name = tool_call.get('name', '')
                    # Tool results are in subsequent ToolMessage
                    pass

            # Check for tool message results
            if hasattr(msg, 'name') and hasattr(msg, 'content'):
                tool_name = msg.name
                try:
                    # Try to parse content as JSON
                    content = msg.content
                    if isinstance(content, str):
                        content = json.loads(content)

                    if tool_name == "sql_query" and isinstance(content, dict):
                        response["sql"] = content.get("sql")
                        response["data"] = content.get("data")
                        response["columns"] = content.get("columns")
                        response["row_count"] = content.get("row_count", 0)
                        if not content.get("success", True):
                            response["success"] = False
                            response["error"] = content.get("error")

                    elif tool_name == "visualize" and isinstance(content, dict):
                        response["chart_type"] = content.get("chart_type")
                        response["chart_config"] = content.get("chart_config")

                except (json.JSONDecodeError, TypeError):
                    pass

        return response

    def _format_sse(self, data: Dict[str, Any]) -> str:
        """Format data as SSE event."""
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    def _parse_react_step(self, node_name: str, messages: List[Any]) -> Dict[str, Any]:
        """Parse ReAct step into structured format.

        Returns:
            Dict with phase, thought, action, tool_name, observation fields
        """
        # Node name to Korean description mapping
        node_descriptions = {
            "agent": "에이전트 처리 중...",
            "tools": "도구 실행 중...",
        }

        result = {
            "phase": "unknown",
            "thought": None,
            "action": None,
            "tool_name": None,
            "observation": None,
            "summary": node_descriptions.get(node_name, f"{node_name} 처리 중...")
        }

        if not messages:
            return result

        for msg in messages:
            # AI message with tool calls = Action phase
            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                result["phase"] = "action"
                tool_names = [tc.get('name', 'unknown') for tc in msg.tool_calls]
                tool_name = tool_names[0] if tool_names else None
                result["tool_name"] = tool_name

                # Use descriptive action text
                action_desc = TOOL_ACTION_DESCRIPTIONS.get(tool_name, f"{tool_name} 실행 중...")
                result["action"] = action_desc
                result["summary"] = action_desc

                # Extract thought from content if present (500자로 확장)
                if msg.content:
                    result["thought"] = msg.content[:500] + "..." if len(msg.content) > 500 else msg.content

            # Tool message = Observation phase
            elif hasattr(msg, 'name') and hasattr(msg, 'content'):
                result["phase"] = "observation"
                tool_name = msg.name
                result["tool_name"] = tool_name

                # Summarize observation (300자로 확장) - prefix는 summary에만, observation에는 내용만
                content = msg.content
                if isinstance(content, str) and len(content) > 300:
                    obs_content = content[:300] + "..."
                else:
                    obs_content = str(content)[:300]

                # summary에 prefix, observation에는 내용만 (프론트엔드에서 조합)
                if tool_name:
                    obs_prefix = TOOL_OBSERVATION_PREFIXES.get(tool_name, f"{tool_name} 결과")
                else:
                    obs_prefix = "최종 결과 요약"
                result["observation"] = obs_content  # 내용만
                result["summary"] = obs_prefix  # prefix만

            # AI message without tool calls = Thought or Final Answer
            elif isinstance(msg, AIMessage) and msg.content:
                if node_name == "agent":
                    result["phase"] = "thinking"
                    result["thought"] = msg.content[:500] + "..." if len(msg.content) > 500 else msg.content
                    result["summary"] = "추론 중..."
                else:
                    result["phase"] = "complete"
                    result["summary"] = "완료"

        return result

    def _summarize_step(self, node_name: str, messages: List[Any]) -> str:
        """Create brief summary of a step (legacy method)."""
        if not messages:
            return f"{node_name} 처리 중..."

        for msg in messages:
            if hasattr(msg, 'tool_calls') and msg.tool_calls:
                tool_names = [tc.get('name', 'unknown') for tc in msg.tool_calls]
                descriptions = [TOOL_ACTION_DESCRIPTIONS.get(tn, tn) for tn in tool_names]
                return ', '.join(descriptions)
            if hasattr(msg, 'name'):
                return TOOL_OBSERVATION_PREFIXES.get(msg.name, f"{msg.name} 결과")
            if isinstance(msg, AIMessage) and msg.content:
                return msg.content[:100] + "..." if len(msg.content) > 100 else msg.content

        return f"{node_name} 완료"


async def run_react_agent(
    user_query: str,
    session_id: Optional[str] = None,
    llm_model: Optional[str] = None,
    target_id: Optional[str] = None,
    stream: bool = False
) -> Dict[str, Any]:
    """Convenience function to run ReAct agent.

    Args:
        user_query: User's natural language question
        session_id: Session identifier (auto-generated if not provided)
        llm_model: LLM model to use
        target_id: Target database identifier
        stream: Whether to return streaming generator

    Returns:
        Dict with agent response or AsyncGenerator if stream=True
    """
    from uuid import uuid4

    session_id = session_id or str(uuid4())

    agent = ReActSQLAgent(
        session_id=session_id,
        llm_model=llm_model,
        target_id=target_id
    )

    if stream:
        return agent.run_stream(user_query)
    else:
        return await agent.run(user_query)
