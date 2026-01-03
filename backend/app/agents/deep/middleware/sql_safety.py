"""
SQL Safety Middleware.
======================

위험한 SQL 패턴을 감지하고 차단하는 Middleware입니다.

기능:
- DDL/DML 키워드 감지 (DROP, DELETE, INSERT 등)
- 위험 수준 분류 (low, medium, high)
- 안전한 쿼리 자동 통과 (auto_approve_safe 옵션)

Usage:
    >>> middleware = SQLSafetyMiddleware()
    >>> is_safe, risk_info = middleware.analyze_sql("SELECT * FROM users")
    >>> # is_safe=True, risk_info={"level": "low", "factors": []}
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from app.agents.deep.middleware.base import BaseMiddleware


class RiskLevel:
    """SQL 위험 수준 상수."""

    LOW = "low"
    """안전한 읽기 전용 쿼리"""

    MEDIUM = "medium"
    """주의 필요 (복잡한 조인, 서브쿼리 등)"""

    HIGH = "high"
    """위험 (DDL/DML 감지)"""

    BLOCKED = "blocked"
    """차단됨 (실행 불가)"""


class SQLSafetyMiddleware(BaseMiddleware):
    """
    SQL 안전성 검사 Middleware.

    모든 SQL 쿼리를 검사하여 위험 수준을 분류하고,
    고위험 쿼리는 차단합니다.

    Attributes:
        dangerous_keywords: 차단할 DDL/DML 키워드 목록
        warning_patterns: 경고 수준 패턴 목록
        auto_approve_low_risk: 저위험 쿼리 자동 승인 여부
    """

    # DDL/DML 키워드 (HIGH 위험)
    DEFAULT_DANGEROUS_KEYWORDS = [
        "DROP",
        "DELETE",
        "TRUNCATE",
        "ALTER",
        "CREATE",
        "INSERT",
        "UPDATE",
        "GRANT",
        "REVOKE",
        "EXEC",
        "EXECUTE",
        "CALL",
    ]

    # 주의 필요 패턴 (MEDIUM 위험)
    DEFAULT_WARNING_PATTERNS = [
        r";\s*SELECT",  # 다중 문장
        r"--",  # SQL 주석 (SQL Injection 가능성)
        r"/\*",  # 블록 주석
        r"UNION\s+ALL",  # UNION (데이터 추출 시도 가능)
        r"INTO\s+OUTFILE",  # 파일 쓰기
        r"INTO\s+DUMPFILE",  # 파일 덤프
        r"LOAD_FILE",  # 파일 읽기
        r"INFORMATION_SCHEMA",  # 메타데이터 접근
        r"SLEEP\s*\(",  # 시간 기반 공격
        r"BENCHMARK\s*\(",  # 벤치마크 함수
        r"USER\s*\(\s*\)",  # 사용자 정보
        r"DATABASE\s*\(\s*\)",  # DB 정보
    ]

    def __init__(
        self,
        dangerous_keywords: Optional[List[str]] = None,
        warning_patterns: Optional[List[str]] = None,
        auto_approve_low_risk: bool = False,
    ):
        """
        SQLSafetyMiddleware 초기화.

        Args:
            dangerous_keywords: 차단할 키워드 (기본: DDL/DML)
            warning_patterns: 경고 패턴 (기본: 주입 시도)
            auto_approve_low_risk: 저위험 쿼리 자동 승인 (기본: False)
        """
        self.dangerous_keywords = dangerous_keywords or self.DEFAULT_DANGEROUS_KEYWORDS
        self.warning_patterns = warning_patterns or self.DEFAULT_WARNING_PATTERNS
        self.auto_approve_low_risk = auto_approve_low_risk

        # 컴파일된 패턴 (성능 최적화)
        self._keyword_pattern = self._compile_keyword_pattern()
        self._warning_patterns = [re.compile(p, re.IGNORECASE) for p in self.warning_patterns]

    @property
    def name(self) -> str:
        """Middleware 이름."""
        return "sql_safety"

    @property
    def system_prompt_addition(self) -> str:
        """시스템 프롬프트 추가."""
        return """
## SQL Safety Rules
- Only generate SELECT or WITH statements (read-only queries)
- Never include DDL commands (DROP, CREATE, ALTER)
- Never include DML commands (INSERT, UPDATE, DELETE)
- Avoid multi-statement queries (no semicolons except at the end)
- Do not access system tables (INFORMATION_SCHEMA) unless necessary
"""

    @property
    def state_schema_additions(self) -> Dict[str, Any]:
        """상태 스키마 추가."""
        return {
            "sql_risk_level": "low",
            "sql_risk_factors": [],
        }

    def _compile_keyword_pattern(self) -> re.Pattern:
        """키워드 패턴을 컴파일."""
        keywords = "|".join(re.escape(kw) for kw in self.dangerous_keywords)
        return re.compile(rf"\b({keywords})\b", re.IGNORECASE)

    def analyze_sql(self, sql: str) -> Tuple[bool, Dict[str, Any]]:
        """
        SQL을 분석하여 위험 수준을 반환합니다.

        Args:
            sql: 분석할 SQL 쿼리

        Returns:
            (안전 여부, 위험 정보)
            - 안전 여부: True면 실행 가능
            - 위험 정보: {"level": "low|medium|high|blocked", "factors": [...]}
        """
        risk_factors = []
        risk_level = RiskLevel.LOW

        sql_stripped = sql.strip()

        # 1. 빈 SQL 체크
        if not sql_stripped:
            return False, {
                "level": RiskLevel.BLOCKED,
                "factors": ["Empty SQL query"],
            }

        # 2. SELECT/WITH로 시작하는지 체크
        sql_upper = sql_stripped.upper()
        if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH")):
            # EXPLAIN은 허용
            if not sql_upper.startswith("EXPLAIN"):
                risk_factors.append("Query does not start with SELECT, WITH, or EXPLAIN")
                risk_level = RiskLevel.HIGH

        # 3. 위험 키워드 체크
        keyword_matches = self._keyword_pattern.findall(sql_upper)
        if keyword_matches:
            unique_keywords = list(set(match.upper() for match in keyword_matches))
            risk_factors.append(f"Dangerous keywords detected: {', '.join(unique_keywords)}")
            risk_level = RiskLevel.BLOCKED

        # 4. 경고 패턴 체크
        for pattern in self._warning_patterns:
            if pattern.search(sql):
                risk_factors.append(f"Warning pattern detected: {pattern.pattern}")
                if risk_level == RiskLevel.LOW:
                    risk_level = RiskLevel.MEDIUM

        # 5. 다중 문장 체크 (마지막 세미콜론 제외)
        sql_without_trailing = sql_stripped.rstrip(";")
        if ";" in sql_without_trailing:
            risk_factors.append("Multiple statements detected")
            risk_level = RiskLevel.HIGH

        # 결과 반환
        is_safe = risk_level not in [RiskLevel.HIGH, RiskLevel.BLOCKED]

        return is_safe, {
            "level": risk_level,
            "factors": risk_factors,
        }

    def validate_sql(self, sql: str) -> Tuple[bool, Optional[str]]:
        """
        SQL 유효성 검사 (호환성 메서드).

        Args:
            sql: 검증할 SQL

        Returns:
            (유효 여부, 오류 메시지)
        """
        is_safe, risk_info = self.analyze_sql(sql)

        if is_safe:
            return True, None

        return False, "; ".join(risk_info["factors"])

    def should_auto_approve(self, sql: str) -> bool:
        """
        자동 승인 가능한 SQL인지 확인합니다.

        Args:
            sql: 확인할 SQL

        Returns:
            자동 승인 가능 여부
        """
        if not self.auto_approve_low_risk:
            return False

        is_safe, risk_info = self.analyze_sql(sql)
        return is_safe and risk_info["level"] == RiskLevel.LOW

    async def wrap_tool_call(
        self,
        state: Dict[str, Any],
        tool_name: str,
        tool_input: Any,
        tool_output: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        도구 호출 후 SQL 안전성 검사.

        query_generate 노드에서 생성된 SQL을 검사합니다.
        """
        # query_generate 노드 출력 검사
        if tool_name == "query_generate":
            generated_sql = state.get("generated_sql", "")

            if generated_sql:
                is_safe, risk_info = self.analyze_sql(generated_sql)

                state_update = {
                    "sql_risk_level": risk_info["level"],
                    "sql_risk_factors": risk_info["factors"],
                }

                if not is_safe:
                    # 위험한 SQL 감지 - 상태에 오류 설정
                    state_update["is_safe"] = False
                    state_update["safety_issues"] = risk_info["factors"]

                return tool_output, state_update

        return tool_output, None


# 싱글톤 인스턴스
_sql_safety_middleware: Optional[SQLSafetyMiddleware] = None


def get_sql_safety_middleware() -> SQLSafetyMiddleware:
    """SQL 안전성 Middleware 싱글톤 인스턴스를 반환합니다."""
    global _sql_safety_middleware
    if _sql_safety_middleware is None:
        _sql_safety_middleware = SQLSafetyMiddleware()
    return _sql_safety_middleware
