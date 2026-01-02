"""Execution logging for ReAct SQL Agent.

Provides detailed step-by-step logging of ReAct execution
for debugging, monitoring, and analysis purposes.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4
import logging
import json

logger = logging.getLogger(__name__)


class StepType(str, Enum):
    """Types of ReAct execution steps."""
    PLANNING = "planning"
    THOUGHT = "thought"
    ACTION = "action"
    OBSERVATION = "observation"
    FINAL_ANSWER = "final_answer"
    ERROR = "error"


@dataclass
class ReActStepLog:
    """Log entry for a single ReAct step."""
    step_number: int
    step_type: StepType
    content: str
    tool_name: Optional[str] = None
    tool_input: Optional[Dict[str, Any]] = None
    tool_output: Optional[Any] = None
    duration_ms: int = 0
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "step_number": self.step_number,
            "step_type": self.step_type.value,
            "content": self.content,
            "tool_name": self.tool_name,
            "tool_input": self.tool_input,
            "tool_output": self._truncate_output(self.tool_output),
            "duration_ms": self.duration_ms,
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata
        }

    def _truncate_output(self, output: Any, max_length: int = 1000) -> Any:
        """Truncate large outputs for logging."""
        if output is None:
            return None
        if isinstance(output, str):
            return output[:max_length] + "..." if len(output) > max_length else output
        if isinstance(output, dict):
            # Truncate data arrays
            result = {}
            for k, v in output.items():
                if k == "data" and isinstance(v, list) and len(v) > 5:
                    result[k] = v[:5]
                    result["_data_truncated"] = True
                    result["_total_rows"] = len(v)
                else:
                    result[k] = v
            return result
        return output


class ReActLogger:
    """Logger for ReAct agent execution."""

    def __init__(self, session_id: str, user_query: str = ""):
        self.session_id = session_id
        self.execution_id = str(uuid4())
        self.user_query = user_query
        self.steps: List[ReActStepLog] = []
        self.started_at = datetime.utcnow()
        self.completed_at: Optional[datetime] = None
        self._step_counter = 0

    def log_start(self, user_query: str):
        """Log execution start."""
        self.user_query = user_query
        self.started_at = datetime.utcnow()
        logger.info(f"[ReAct:{self.execution_id[:8]}] Started: {user_query[:100]}")

    def log_thought(self, thought: str):
        """Log a thought step."""
        self._step_counter += 1
        step = ReActStepLog(
            step_number=self._step_counter,
            step_type=StepType.THOUGHT,
            content=thought
        )
        self.steps.append(step)
        logger.debug(f"[ReAct:{self.execution_id[:8]}] Thought: {thought[:200]}")

    def log_action(
        self,
        tool_name: str,
        tool_input: Dict[str, Any],
        tool_output: Any,
        duration_ms: int = 0
    ):
        """Log an action (tool call) step."""
        step = ReActStepLog(
            step_number=self._step_counter,
            step_type=StepType.ACTION,
            content=f"Called {tool_name}",
            tool_name=tool_name,
            tool_input=tool_input,
            tool_output=tool_output,
            duration_ms=duration_ms
        )
        self.steps.append(step)

        # Log summary
        output_summary = self._get_output_summary(tool_output)
        logger.info(
            f"[ReAct:{self.execution_id[:8]}] Action: {tool_name} "
            f"({duration_ms}ms) -> {output_summary}"
        )

    def log_observation(self, observation: str):
        """Log an observation step."""
        step = ReActStepLog(
            step_number=self._step_counter,
            step_type=StepType.OBSERVATION,
            content=observation[:500] if observation else ""
        )
        self.steps.append(step)
        logger.debug(f"[ReAct:{self.execution_id[:8]}] Observation: {observation[:200]}")

    def log_intermediate_step(self, intermediate_step: tuple):
        """Log a LangChain intermediate step (action, observation)."""
        action, observation = intermediate_step

        # Parse tool info
        tool_name = getattr(action, 'tool', 'unknown')
        tool_input = getattr(action, 'tool_input', {})

        # Log action
        self.log_action(
            tool_name=tool_name,
            tool_input=tool_input if isinstance(tool_input, dict) else {"input": tool_input},
            tool_output=observation if isinstance(observation, dict) else {"result": str(observation)[:500]}
        )

    def log_final_answer(self, answer: str):
        """Log final answer."""
        step = ReActStepLog(
            step_number=self._step_counter + 1,
            step_type=StepType.FINAL_ANSWER,
            content=answer
        )
        self.steps.append(step)
        self.completed_at = datetime.utcnow()
        logger.info(f"[ReAct:{self.execution_id[:8]}] Completed: {answer[:100]}")

    def log_error(self, error: str, metadata: Optional[Dict] = None):
        """Log an error."""
        step = ReActStepLog(
            step_number=self._step_counter,
            step_type=StepType.ERROR,
            content=error,
            metadata=metadata or {}
        )
        self.steps.append(step)
        logger.error(f"[ReAct:{self.execution_id[:8]}] Error: {error}")

    def get_summary(self) -> Dict[str, Any]:
        """Get execution summary."""
        duration_ms = 0
        if self.completed_at and self.started_at:
            duration_ms = int((self.completed_at - self.started_at).total_seconds() * 1000)
        elif self.started_at:
            duration_ms = int((datetime.utcnow() - self.started_at).total_seconds() * 1000)

        tools_used = list(set(
            step.tool_name for step in self.steps
            if step.tool_name is not None
        ))

        return {
            "execution_id": self.execution_id,
            "session_id": self.session_id,
            "user_query": self.user_query,
            "total_steps": len(self.steps),
            "tools_used": tools_used,
            "duration_ms": duration_ms,
            "started_at": self.started_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "success": any(s.step_type == StepType.FINAL_ANSWER for s in self.steps),
            "has_error": any(s.step_type == StepType.ERROR for s in self.steps)
        }

    def get_steps(self) -> List[Dict[str, Any]]:
        """Get all steps as dictionaries."""
        return [step.to_dict() for step in self.steps]

    def get_full_log(self) -> Dict[str, Any]:
        """Get complete execution log."""
        return {
            **self.get_summary(),
            "steps": self.get_steps()
        }

    def _get_output_summary(self, output: Any) -> str:
        """Get a brief summary of tool output."""
        if output is None:
            return "None"
        if isinstance(output, dict):
            if "success" in output:
                success = output.get("success", False)
                if "row_count" in output:
                    return f"{'OK' if success else 'FAIL'}, {output['row_count']} rows"
                return "OK" if success else "FAIL"
            if "matched_terms" in output:
                count = len(output.get("matched_terms", []))
                return f"{count} terms matched"
            if "chart_type" in output:
                return f"chart: {output['chart_type']}"
        return str(output)[:100]

    def to_sse_events(self) -> List[str]:
        """Convert steps to SSE events for streaming."""
        events = []
        for step in self.steps:
            event_data = {
                "type": "react_step",
                "step": step.to_dict()
            }
            events.append(f"data: {json.dumps(event_data, ensure_ascii=False)}\n\n")
        return events
