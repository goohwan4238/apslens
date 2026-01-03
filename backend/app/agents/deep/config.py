"""
Deep Agent Configuration.
=========================

Deep Agent의 설정을 관리하는 모듈입니다.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class ApprovalDecision(str, Enum):
    """사용자 승인 결정 타입"""
    APPROVE = "approve"  # 승인 (원본 SQL 실행)
    EDIT = "edit"        # 수정 후 승인 (수정된 SQL 실행)
    REJECT = "reject"    # 거부 (대안 제시)


@dataclass
class DeepAgentConfig:
    """Deep Agent 설정"""

    # 모델 설정
    model: str = "gpt-4o"
    temperature: float = 0
    max_tokens: int = 4096

    # 승인 설정
    require_approval: bool = True
    approval_tools: List[str] = field(default_factory=lambda: ["query_execute"])

    # 자동 재시도 설정
    max_retry_attempts: int = 3
    retry_delay_seconds: float = 1.0

    # 대용량 결과 제한
    max_result_rows: int = 10000

    # 세션 복구 타임아웃 (분)
    session_recovery_timeout_minutes: int = 30

    # 위험한 SQL 키워드
    dangerous_keywords: List[str] = field(default_factory=lambda: [
        "DROP", "DELETE", "TRUNCATE", "ALTER", "CREATE", "INSERT", "UPDATE"
    ])


# 기본 설정
DEFAULT_CONFIG = DeepAgentConfig()


@dataclass
class ApprovalRequest:
    """승인 요청 데이터"""
    tool: str
    message: str
    allowed_decisions: List[str]
    details: Dict[str, Any]
    thread_id: str
    checkpoint_id: Optional[str] = None


@dataclass
class ApprovalResponse:
    """승인 응답 데이터"""
    decision: ApprovalDecision
    edited_sql: Optional[str] = None
    feedback: Optional[str] = None
