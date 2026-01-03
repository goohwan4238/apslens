"""
Approval Handler for Deep Agent.
================================

SQL 쿼리 승인 요청을 처리하는 핸들러입니다.
"""

import re
from typing import Any, Dict, List, Optional, Set

from app.agents.deep.config import (
    ApprovalDecision,
    ApprovalResponse,
    DEFAULT_CONFIG,
)


class ApprovalHandler:
    """
    SQL 승인 처리 핸들러.

    기능:
    - SQL 수정 검증
    - 세션 내 승인 패턴 기억 (자동 승인용)
    - 화이트리스트 패턴 관리
    """

    def __init__(self):
        """핸들러 초기화"""
        # 세션 내 승인된 SQL 패턴 (정규화된 형태)
        self._session_approved_patterns: Set[str] = set()

        # 화이트리스트 패턴 (영구 저장용)
        self._whitelist_patterns: Set[str] = set()

    def validate_sql(self, sql: str) -> tuple[bool, Optional[str]]:
        """
        SQL을 검증합니다.

        위험한 키워드 (DROP, DELETE 등)가 포함되면 거부합니다.

        Args:
            sql: 검증할 SQL

        Returns:
            (유효 여부, 오류 메시지)
        """
        dangerous_keywords = DEFAULT_CONFIG.dangerous_keywords
        sql_upper = sql.upper()

        for keyword in dangerous_keywords:
            # 키워드가 단어로 존재하는지 체크 (부분 문자열 제외)
            pattern = rf'\b{keyword}\b'
            if re.search(pattern, sql_upper):
                return False, f"위험한 SQL 키워드 '{keyword}'가 포함되어 있습니다."

        # 기본 구문 체크 (SELECT로 시작하는지)
        sql_stripped = sql.strip().upper()
        if not sql_stripped.startswith('SELECT') and not sql_stripped.startswith('WITH'):
            return False, "SELECT 또는 WITH 문만 허용됩니다."

        return True, None

    def check_auto_approve(self, sql: str) -> bool:
        """
        자동 승인 가능한 SQL인지 확인합니다.

        세션 내 비슷한 패턴이 이미 승인되었으면 자동 승인합니다.

        Args:
            sql: 확인할 SQL

        Returns:
            자동 승인 가능 여부
        """
        normalized = self._normalize_sql(sql)

        # 세션 내 승인된 패턴 확인
        if normalized in self._session_approved_patterns:
            return True

        # 화이트리스트 패턴 확인
        for pattern in self._whitelist_patterns:
            if self._is_similar_pattern(normalized, pattern):
                return True

        return False

    def add_approved_pattern(self, sql: str, save_to_whitelist: bool = False):
        """
        승인된 SQL 패턴을 추가합니다.

        Args:
            sql: 승인된 SQL
            save_to_whitelist: 화이트리스트에 영구 저장할지 여부
        """
        normalized = self._normalize_sql(sql)
        self._session_approved_patterns.add(normalized)

        if save_to_whitelist:
            self._whitelist_patterns.add(normalized)

    def clear_session_patterns(self):
        """세션 내 승인 패턴을 초기화합니다."""
        self._session_approved_patterns.clear()

    def process_approval(
        self,
        decision: ApprovalDecision,
        original_sql: str,
        edited_sql: Optional[str] = None,
        feedback: Optional[str] = None,
    ) -> ApprovalResponse:
        """
        승인 결정을 처리합니다.

        Args:
            decision: 사용자 결정 (approve/edit/reject)
            original_sql: 원본 SQL
            edited_sql: 수정된 SQL (edit인 경우)
            feedback: 사용자 피드백

        Returns:
            처리된 승인 응답
        """
        response = ApprovalResponse(
            decision=decision,
            edited_sql=edited_sql,
            feedback=feedback,
        )

        if decision == ApprovalDecision.APPROVE:
            # 원본 SQL 패턴 저장
            self.add_approved_pattern(original_sql)

        elif decision == ApprovalDecision.EDIT:
            if edited_sql:
                # 수정된 SQL 검증
                is_valid, error_msg = self.validate_sql(edited_sql)
                if not is_valid:
                    # 검증 실패 시 원본 SQL 반환
                    response.edited_sql = None
                    response.feedback = error_msg
                else:
                    # 수정된 SQL 패턴 저장
                    self.add_approved_pattern(edited_sql)

        # REJECT의 경우 별도 처리 없음 (대안 제시는 agent에서 처리)

        return response

    def _normalize_sql(self, sql: str) -> str:
        """
        SQL을 정규화합니다.

        리터럴 값을 제거하여 패턴 비교가 가능하게 합니다.
        예: "WHERE id = 5" → "WHERE id = ?"

        Args:
            sql: 정규화할 SQL

        Returns:
            정규화된 SQL
        """
        # 문자열 리터럴 제거 ('...')
        normalized = re.sub(r"'[^']*'", "'?'", sql)

        # 숫자 리터럴 제거
        normalized = re.sub(r'\b\d+\b', '?', normalized)

        # 연속 공백 제거
        normalized = re.sub(r'\s+', ' ', normalized)

        # 소문자로 변환
        normalized = normalized.lower().strip()

        return normalized

    def _is_similar_pattern(self, sql1: str, sql2: str) -> bool:
        """
        두 SQL 패턴이 유사한지 확인합니다.

        Args:
            sql1: 첫 번째 SQL (정규화된 형태)
            sql2: 두 번째 SQL (정규화된 형태)

        Returns:
            유사 여부
        """
        # 간단한 동등성 비교 (향후 개선 가능)
        return sql1 == sql2


# 싱글톤 인스턴스
_approval_handler: Optional[ApprovalHandler] = None


def get_approval_handler() -> ApprovalHandler:
    """승인 핸들러 싱글톤 인스턴스를 반환합니다."""
    global _approval_handler
    if _approval_handler is None:
        _approval_handler = ApprovalHandler()
    return _approval_handler
