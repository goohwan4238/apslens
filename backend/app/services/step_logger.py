"""Step-by-step logging service for LangGraph agent execution."""

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


def safe_print(msg: str) -> None:
    """Windows cp949 인코딩 에러를 방지하는 print 함수."""
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode('ascii', errors='replace').decode('ascii'))


class StepStatus(str, Enum):
    """Status of a step execution."""
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    ERROR = "error"
    SKIPPED = "skipped"


class StepType(str, Enum):
    """Types of steps in the SQL agent workflow."""
    REWRITE_QUERY = "rewrite_query"
    GLOSSARY_PRE_SEARCH = "glossary_pre_search"  # Domain knowledge lookup
    SEARCH_SCHEMA = "search_schema"
    GENERATE_SQL = "generate_sql"
    VALIDATE_QUERY = "validate_query"
    EXECUTE_QUERY = "execute_query"
    EVALUATE_RESULTS = "evaluate_results"
    CREATE_VISUALIZATION = "create_visualization"
    GENERATE_RESPONSE = "generate_response"


STEP_LABELS = {
    StepType.REWRITE_QUERY: "Rewriting Query",
    StepType.GLOSSARY_PRE_SEARCH: "Domain Knowledge Lookup",
    StepType.SEARCH_SCHEMA: "Search Schema",
    StepType.GENERATE_SQL: "Generating SQL",
    StepType.VALIDATE_QUERY: "Validating Query",
    StepType.EXECUTE_QUERY: "Executing Query",
    StepType.EVALUATE_RESULTS: "Evaluating Results",
    StepType.CREATE_VISUALIZATION: "Creating Visualization",
    StepType.GENERATE_RESPONSE: "Generating Response",
}


@dataclass
class StepLog:
    """Individual step log entry."""
    step_type: StepType
    status: StepStatus
    label: str
    started_at: datetime
    ended_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    input_data: Optional[Dict[str, Any]] = None
    output_data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "step_type": self.step_type.value,
            "status": self.status.value,
            "label": self.label,
            "started_at": self.started_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "duration_ms": self.duration_ms,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "error": self.error,
            "details": self.details,
        }


@dataclass
class ExecutionLog:
    """Complete execution log for a query."""
    execution_id: str
    session_id: str
    user_query: str
    started_at: datetime
    ended_at: Optional[datetime] = None
    total_duration_ms: Optional[int] = None
    status: StepStatus = StepStatus.RUNNING
    steps: List[StepLog] = field(default_factory=list)
    final_result: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "execution_id": self.execution_id,
            "session_id": self.session_id,
            "user_query": self.user_query,
            "started_at": self.started_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "total_duration_ms": self.total_duration_ms,
            "status": self.status.value,
            "steps": [step.to_dict() for step in self.steps],
            "final_result": self.final_result,
        }


class StepLogger:
    """Logger for tracking step-by-step execution of the SQL agent."""

    def __init__(self, session_id: str, user_query: str):
        self.execution_id = str(uuid.uuid4())
        self.session_id = session_id
        self.user_query = user_query
        self.started_at = datetime.now()
        self.steps: List[StepLog] = []
        self._current_step: Optional[StepLog] = None
        self._start_time: Optional[float] = None

    def start_step(
        self,
        step_type: StepType,
        input_data: Optional[Dict[str, Any]] = None
    ) -> None:
        """Start a new step."""
        self._start_time = time.time()
        self._current_step = StepLog(
            step_type=step_type,
            status=StepStatus.RUNNING,
            label=STEP_LABELS.get(step_type, step_type.value),
            started_at=datetime.now(),
            input_data=self._sanitize_data(input_data),
        )
        self.steps.append(self._current_step)
        safe_print(f"[STEP] Started: {self._current_step.label}")

    def end_step(
        self,
        status: StepStatus = StepStatus.SUCCESS,
        output_data: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """End the current step."""
        if self._current_step is None:
            return

        end_time = time.time()
        self._current_step.ended_at = datetime.now()
        self._current_step.status = status
        self._current_step.output_data = self._sanitize_data(output_data)
        self._current_step.error = error
        if details:
            self._current_step.details = details

        if self._start_time:
            self._current_step.duration_ms = int((end_time - self._start_time) * 1000)

        status_icon = "[OK]" if status == StepStatus.SUCCESS else "[ERR]" if status == StepStatus.ERROR else "[SKIP]"
        safe_print(f"[STEP] {status_icon} Completed: {self._current_step.label} ({self._current_step.duration_ms}ms)")

        self._current_step = None
        self._start_time = None

    def log_step(
        self,
        step_type: StepType,
        status: StepStatus,
        input_data: Optional[Dict[str, Any]] = None,
        output_data: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Log a complete step at once."""
        now = datetime.now()
        step = StepLog(
            step_type=step_type,
            status=status,
            label=STEP_LABELS.get(step_type, step_type.value),
            started_at=now,
            ended_at=now,
            duration_ms=duration_ms,
            input_data=self._sanitize_data(input_data),
            output_data=self._sanitize_data(output_data),
            error=error,
            details=details or {},
        )
        self.steps.append(step)

        status_icon = "[OK]" if status == StepStatus.SUCCESS else "[ERR]" if status == StepStatus.ERROR else "[SKIP]"
        safe_print(f"[STEP] {status_icon} {step.label}: {details or ''}")

    def get_execution_log(self) -> ExecutionLog:
        """Get the complete execution log."""
        ended_at = datetime.now()
        total_duration_ms = int((ended_at - self.started_at).total_seconds() * 1000)

        # Determine overall status
        has_error = any(step.status == StepStatus.ERROR for step in self.steps)
        all_success = all(step.status in (StepStatus.SUCCESS, StepStatus.SKIPPED) for step in self.steps)

        status = StepStatus.ERROR if has_error else StepStatus.SUCCESS if all_success else StepStatus.RUNNING

        return ExecutionLog(
            execution_id=self.execution_id,
            session_id=self.session_id,
            user_query=self.user_query,
            started_at=self.started_at,
            ended_at=ended_at,
            total_duration_ms=total_duration_ms,
            status=status,
            steps=self.steps,
        )

    def _sanitize_data(self, data: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Sanitize data for logging (truncate large values).

        Special handling for debug fields (full_*) to allow longer content.
        """
        if data is None:
            return None

        # Debug fields that should allow more content
        debug_fields = {
            "full_schema_context",
            "full_similar_queries",
            "full_prompt",
            # LLM 컨텍스트 디버깅용 추가 필드
            "full_domain_knowledge_context",
            "full_error_correction_section",
            "full_conversation_section",
            "full_intent_stack_section",
        }

        sanitized = {}
        for key, value in data.items():
            # Debug fields get higher truncation limits
            if key in debug_fields:
                if isinstance(value, str) and len(value) > 50000:
                    sanitized[key] = value[:50000] + "... (truncated)"
                else:
                    sanitized[key] = value
            elif isinstance(value, str) and len(value) > 2000:
                sanitized[key] = value[:2000] + "... (truncated)"
            elif isinstance(value, list) and len(value) > 100:
                sanitized[key] = value[:100]
                sanitized[f"{key}_truncated"] = True
                sanitized[f"{key}_total_count"] = len(value)
            elif isinstance(value, dict):
                sanitized[key] = self._sanitize_data(value)
            else:
                sanitized[key] = value

        return sanitized


# Global storage for execution logs (in production, use Redis or database)
_execution_logs: Dict[str, ExecutionLog] = {}


def store_execution_log(log: ExecutionLog) -> None:
    """Store execution log for later retrieval."""
    _execution_logs[log.execution_id] = log
    # Keep only last 1000 logs
    if len(_execution_logs) > 1000:
        oldest_key = next(iter(_execution_logs))
        del _execution_logs[oldest_key]


def get_execution_log(execution_id: str) -> Optional[ExecutionLog]:
    """Retrieve execution log by ID."""
    return _execution_logs.get(execution_id)


def get_session_logs(session_id: str, limit: int = 50) -> List[ExecutionLog]:
    """Get all execution logs for a session."""
    logs = [log for log in _execution_logs.values() if log.session_id == session_id]
    logs.sort(key=lambda x: x.started_at, reverse=True)
    return logs[:limit]
