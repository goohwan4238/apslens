"""
Human-in-the-Loop Middleware.
=============================

SQL 쿼리 실행 전 사용자 승인을 요청하는 Middleware입니다.

기능:
- 특정 도구 실행 전 인터럽트 (interrupt_before)
- 승인 요청 생성 및 상태 저장
- 승인/수정/거부 처리
- 승인 이력 관리

Usage:
    >>> middleware = HumanInTheLoopMiddleware(interrupt_on=["query_execute"])
    >>> # 그래프 컴파일 시 interrupt_before 설정에 사용
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.agents.deep.middleware.base import BaseMiddleware
from app.agents.deep.middleware.sql_safety import SQLSafetyMiddleware, RiskLevel
from app.agents.deep.state import (
    ApprovalRequest,
    ApprovalDecision,
    ApprovalHistoryItem,
)


class HumanInTheLoopMiddleware(BaseMiddleware):
    """
    Human-in-the-Loop Middleware.

    SQL 쿼리 실행 전 사용자 승인을 요청합니다.
    LangGraph의 interrupt_before 기능과 통합됩니다.

    Attributes:
        interrupt_on: 인터럽트할 노드 목록
        auto_approve_safe: 안전한 쿼리 자동 승인 여부
        sql_safety: SQL 안전성 검사 Middleware
    """

    def __init__(
        self,
        interrupt_on: Optional[List[str]] = None,
        auto_approve_safe: bool = False,
        sql_safety: Optional[SQLSafetyMiddleware] = None,
    ):
        """
        HumanInTheLoopMiddleware 초기화.

        Args:
            interrupt_on: 인터럽트할 노드 목록 (기본: ["query_execute"])
            auto_approve_safe: 저위험 쿼리 자동 승인 (기본: False)
            sql_safety: SQL 안전성 검사 Middleware (자동 생성)
        """
        self.interrupt_on = interrupt_on or ["query_execute"]
        self.auto_approve_safe = auto_approve_safe
        self.sql_safety = sql_safety or SQLSafetyMiddleware(
            auto_approve_low_risk=auto_approve_safe
        )

    @property
    def name(self) -> str:
        """Middleware 이름."""
        return "human_in_the_loop"

    @property
    def system_prompt_addition(self) -> str:
        """시스템 프롬프트 추가."""
        return """
## Approval Process
Before executing any SQL query, the system will:
1. Analyze the query for safety (risk level: low, medium, high)
2. Request user approval for execution
3. Allow users to approve, edit, or reject the query
4. Record the decision in approval history

Always explain your SQL clearly so users can make informed decisions.
"""

    @property
    def state_schema_additions(self) -> Dict[str, Any]:
        """상태 스키마 추가."""
        return {
            "pending_approval": None,
            "approval_history": [],
            "auto_approve_enabled": self.auto_approve_safe,
        }

    def create_approval_request(
        self,
        sql: str,
        explanation: str = "",
        state: Optional[Dict[str, Any]] = None,
    ) -> ApprovalRequest:
        """
        승인 요청을 생성합니다.

        Args:
            sql: 실행할 SQL
            explanation: SQL 설명
            state: 현재 상태 (위험 분석용)

        Returns:
            ApprovalRequest 인스턴스
        """
        # SQL 위험 분석
        _, risk_info = self.sql_safety.analyze_sql(sql)
        risk_level = risk_info["level"]
        risk_factors = risk_info["factors"]

        return ApprovalRequest(
            sql=sql,
            explanation=explanation,
            risk_level=risk_level,
            risk_factors=risk_factors,
            created_at=datetime.utcnow(),
            request_id=str(uuid.uuid4()),
        )

    def should_auto_approve(
        self,
        sql: str,
        state: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """
        자동 승인 가능한지 확인합니다.

        Args:
            sql: 확인할 SQL
            state: 현재 상태

        Returns:
            자동 승인 가능 여부
        """
        if not self.auto_approve_safe:
            return False

        return self.sql_safety.should_auto_approve(sql)

    def process_approval(
        self,
        decision: ApprovalDecision,
        request: ApprovalRequest,
        edited_sql: Optional[str] = None,
        feedback: str = "",
    ) -> Tuple[ApprovalHistoryItem, Optional[Dict[str, Any]]]:
        """
        승인 결정을 처리합니다.

        Args:
            decision: 사용자 결정
            request: 원본 승인 요청
            edited_sql: 수정된 SQL (EDITED인 경우)
            feedback: 사용자 피드백

        Returns:
            (승인 이력 항목, 상태 업데이트)
        """
        now = datetime.utcnow()

        # 승인 이력 항목 생성
        history_item = ApprovalHistoryItem(
            request=request,
            decision=decision,
            edited_sql=edited_sql,
            feedback=feedback,
            decided_at=now,
        )

        # 상태 업데이트
        state_update: Dict[str, Any] = {
            "pending_approval": None,  # 승인 요청 클리어
        }

        if decision == ApprovalDecision.APPROVED:
            # 원본 SQL 그대로 사용
            pass

        elif decision == ApprovalDecision.EDITED:
            # 수정된 SQL로 교체
            if edited_sql:
                # 수정된 SQL 안전성 검사
                is_safe, error_msg = self.sql_safety.validate_sql(edited_sql)
                if is_safe:
                    state_update["generated_sql"] = edited_sql
                else:
                    # 검증 실패 시 에러 상태 설정
                    state_update["error"] = f"수정된 SQL 검증 실패: {error_msg}"
                    state_update["should_retry"] = False

        elif decision == ApprovalDecision.REJECTED:
            # 거부됨 - 에러 상태 설정
            state_update["error"] = feedback or "사용자가 쿼리 실행을 거부했습니다."
            state_update["should_retry"] = False
            state_update["execution_success"] = False

        return history_item, state_update

    async def before_agent(
        self,
        state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        에이전트 실행 전 상태 초기화.

        Returns:
            초기 상태 업데이트
        """
        return {
            "auto_approve_enabled": self.auto_approve_safe,
        }

    async def wrap_tool_call(
        self,
        state: Dict[str, Any],
        tool_name: str,
        tool_input: Any,
        tool_output: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        도구 호출 전후 처리.

        query_generate 후 승인 요청을 생성합니다.
        """
        # query_generate 완료 시 승인 요청 준비
        if tool_name == "query_generate":
            sql = state.get("generated_sql", "")
            explanation = state.get("sql_explanation", "")

            if sql:
                # 자동 승인 가능한지 확인
                if self.should_auto_approve(sql, state):
                    return tool_output, {"auto_approved": True}

                # 승인 요청 생성
                request = self.create_approval_request(sql, explanation, state)

                return tool_output, {
                    "pending_approval": request.to_dict(),
                }

        return tool_output, None

    def get_interrupt_nodes(self) -> List[str]:
        """
        인터럽트할 노드 목록을 반환합니다.

        LangGraph compile() 시 interrupt_before 파라미터에 전달됩니다.
        """
        return self.interrupt_on


# 편의 함수


def create_approval_response(
    decision: str,
    edited_sql: Optional[str] = None,
    feedback: str = "",
) -> Tuple[ApprovalDecision, Optional[str], str]:
    """
    사용자 입력으로부터 승인 응답을 생성합니다.

    Args:
        decision: "approve", "edit", "reject"
        edited_sql: 수정된 SQL (edit인 경우)
        feedback: 사용자 피드백

    Returns:
        (ApprovalDecision, edited_sql, feedback)
    """
    decision_map = {
        "approve": ApprovalDecision.APPROVED,
        "approved": ApprovalDecision.APPROVED,
        "edit": ApprovalDecision.EDITED,
        "edited": ApprovalDecision.EDITED,
        "reject": ApprovalDecision.REJECTED,
        "rejected": ApprovalDecision.REJECTED,
    }

    approval_decision = decision_map.get(decision.lower(), ApprovalDecision.REJECTED)

    return approval_decision, edited_sql, feedback


# 싱글톤 인스턴스
_hitl_middleware: Optional[HumanInTheLoopMiddleware] = None


def get_hitl_middleware(
    interrupt_on: Optional[List[str]] = None,
    auto_approve_safe: bool = False,
) -> HumanInTheLoopMiddleware:
    """
    HITL Middleware 인스턴스를 반환합니다.

    처음 호출 시 설정이 적용되고, 이후 호출에서는 기존 인스턴스가 반환됩니다.
    """
    global _hitl_middleware
    if _hitl_middleware is None:
        _hitl_middleware = HumanInTheLoopMiddleware(
            interrupt_on=interrupt_on,
            auto_approve_safe=auto_approve_safe,
        )
    return _hitl_middleware
