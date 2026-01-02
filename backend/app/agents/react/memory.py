"""Memory management for ReAct SQL Agent.

Implements both short-term (session) and long-term (persistent) memory
following Lilian Weng's agent memory architecture.

Short-term Memory:
- ReAct execution steps within current session
- Conversation history (last N turns)
- Current schema/domain context

Long-term Memory:
- Golden examples from FeedbackService
- User corrections and patterns
- Query history for similarity search
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class ReActStep:
    """Single step in ReAct execution."""
    step_number: int
    thought: str
    action: Optional[str] = None
    action_input: Optional[Dict[str, Any]] = None
    observation: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_number": self.step_number,
            "thought": self.thought,
            "action": self.action,
            "action_input": self.action_input,
            "observation": self.observation[:500] if self.observation else None,
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class ConversationTurn:
    """Single conversation turn."""
    user_query: str
    sql: Optional[str] = None
    result_summary: Optional[str] = None
    success: bool = False
    chart_type: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "user_query": self.user_query,
            "sql": self.sql,
            "result_summary": self.result_summary,
            "success": self.success,
            "chart_type": self.chart_type,
            "timestamp": self.timestamp.isoformat()
        }


class ShortTermMemory:
    """In-context learning memory for current session."""

    def __init__(self, session_id: str, max_turns: int = 10):
        self.session_id = session_id
        self.max_turns = max_turns
        self.react_steps: List[ReActStep] = []
        self.conversation_turns: List[ConversationTurn] = []
        self.current_schema_context: str = ""
        self.current_domain_context: str = ""
        self.intent_stack: Dict[str, Any] = {}

    def add_react_step(
        self,
        step_number: int,
        thought: str,
        action: Optional[str] = None,
        action_input: Optional[Dict] = None,
        observation: Optional[str] = None
    ):
        """Add a ReAct execution step."""
        step = ReActStep(
            step_number=step_number,
            thought=thought,
            action=action,
            action_input=action_input,
            observation=observation
        )
        self.react_steps.append(step)

    def add_conversation_turn(
        self,
        user_query: str,
        sql: Optional[str] = None,
        result_summary: Optional[str] = None,
        success: bool = False,
        chart_type: Optional[str] = None
    ):
        """Add a conversation turn."""
        turn = ConversationTurn(
            user_query=user_query,
            sql=sql,
            result_summary=result_summary,
            success=success,
            chart_type=chart_type
        )
        self.conversation_turns.append(turn)

        # Keep only last N turns
        if len(self.conversation_turns) > self.max_turns:
            self.conversation_turns = self.conversation_turns[-self.max_turns:]

    def clear_react_steps(self):
        """Clear ReAct steps for new query."""
        self.react_steps = []

    def get_context_for_prompt(self) -> str:
        """Generate context string for ReAct prompt."""
        if not self.conversation_turns:
            return ""

        context_parts = ["### Previous Conversation:"]

        for i, turn in enumerate(self.conversation_turns[-5:], 1):
            context_parts.append(f"\n[Turn {i}]")
            context_parts.append(f"User: {turn.user_query}")
            if turn.sql:
                context_parts.append(f"SQL: {turn.sql}")
            if turn.result_summary:
                context_parts.append(f"Result: {turn.result_summary}")
            if turn.chart_type:
                context_parts.append(f"Chart: {turn.chart_type}")

        return "\n".join(context_parts)

    def get_last_successful_query(self) -> Optional[ConversationTurn]:
        """Get the last successful query turn."""
        for turn in reversed(self.conversation_turns):
            if turn.success and turn.sql:
                return turn
        return None


class LongTermMemory:
    """Persistent memory with external storage."""

    def __init__(self, target_id: Optional[str] = None):
        self.target_id = target_id
        self._feedback_service = None

    @property
    def feedback_service(self):
        """Lazy load feedback service."""
        if self._feedback_service is None:
            from app.services.feedback_service import FeedbackService
            self._feedback_service = FeedbackService()
        return self._feedback_service

    async def get_similar_examples(
        self,
        query: str,
        limit: int = 3,
        min_similarity: float = 0.5
    ) -> List[Dict[str, Any]]:
        """Retrieve similar past queries using semantic search."""
        try:
            examples = await self.feedback_service.get_similar_golden_examples(
                user_query=query,
                limit=limit,
                min_similarity=min_similarity,
                target_id=self.target_id
            )
            return examples
        except Exception as e:
            logger.warning(f"Failed to get similar examples: {e}")
            return []

    async def save_successful_query(
        self,
        session_id: str,
        user_query: str,
        sql: str,
        result_summary: Optional[str] = None,
        execution_time_ms: Optional[int] = None
    ):
        """Save a successful query for future retrieval."""
        try:
            await self.feedback_service.record_query(
                session_id=session_id,
                user_query=user_query,
                generated_sql=sql,
                execution_success=True,
                execution_time_ms=execution_time_ms,
                target_id=self.target_id
            )
        except Exception as e:
            logger.warning(f"Failed to save query: {e}")

    async def get_user_patterns(
        self,
        session_id: str,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Get user-specific query patterns."""
        try:
            history = await self.feedback_service.get_query_history(
                session_id=session_id,
                limit=limit,
                target_id=self.target_id
            )
            return history
        except Exception as e:
            logger.warning(f"Failed to get user patterns: {e}")
            return []


class MemoryManager:
    """Unified memory manager for ReAct agent."""

    def __init__(
        self,
        session_id: str,
        target_id: Optional[str] = None,
        max_turns: int = 10
    ):
        self.session_id = session_id
        self.target_id = target_id
        self.short_term = ShortTermMemory(session_id, max_turns)
        self.long_term = LongTermMemory(target_id)

    async def get_context(self) -> str:
        """Get combined context for ReAct prompt."""
        context_parts = []

        # Short-term conversation context
        conv_context = self.short_term.get_context_for_prompt()
        if conv_context:
            context_parts.append(conv_context)

        return "\n\n".join(context_parts) if context_parts else ""

    async def get_few_shot_examples(
        self,
        query: str,
        limit: int = 3
    ) -> List[Dict[str, Any]]:
        """Get few-shot examples from long-term memory."""
        return await self.long_term.get_similar_examples(query, limit)

    async def save_turn(
        self,
        user_query: str,
        result: Dict[str, Any]
    ):
        """Save a completed turn to memory."""
        # Extract relevant info from result
        sql = None
        result_summary = None
        success = False
        chart_type = None

        # Check intermediate steps for SQL
        for step in result.get("intermediate_steps", []):
            action, observation = step
            if action.tool == "sql_query" and isinstance(observation, dict):
                sql = observation.get("sql")
                success = observation.get("success", False)
                if observation.get("data"):
                    row_count = len(observation.get("data", []))
                    result_summary = f"{row_count}개 행 조회됨"
            elif action.tool == "visualize" and isinstance(observation, dict):
                chart_type = observation.get("chart_type")

        # Add to short-term memory
        self.short_term.add_conversation_turn(
            user_query=user_query,
            sql=sql,
            result_summary=result_summary,
            success=success,
            chart_type=chart_type
        )

        # Save to long-term memory if successful
        if success and sql:
            await self.long_term.save_successful_query(
                session_id=self.session_id,
                user_query=user_query,
                sql=sql,
                result_summary=result_summary
            )

    def clear_current_execution(self):
        """Clear current ReAct execution steps."""
        self.short_term.clear_react_steps()
