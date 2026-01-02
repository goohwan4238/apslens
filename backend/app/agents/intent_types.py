"""
Intent Stack - 사용자 수정 의도 추적 시스템.
============================================

연속적인 후속 질문에서 사용자의 수정 의도를 추적하고 누적 적용합니다.

문제 상황:
---------
Q1: "25년 매출 프로젝트 보여줘" → 월별 매출 테이블
Q2: "속성도 추가해줘" → 월별 + 속성 (OK)
Q3: "한 행으로 보여줘" → 한 행, BUT 속성 누락! (문제)

해결책:
-------
Intent Stack으로 수정 의도를 누적 관리:
Q1 → Stack: []
Q2 → Stack: [ADD_COLUMN: 속성]
Q3 → Stack: [ADD_COLUMN: 속성, CHANGE_AGGREGATION: 프로젝트별]
    → SQL 생성 시 모든 의도 반영!
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class IntentType(str, Enum):
    """
    SQL 수정 의도 타입.

    사용자의 후속 질문에서 추출되는 수정 의도를 분류합니다.
    """

    # 컬럼 관련
    ADD_COLUMN = "add_column"
    """컬럼 추가. 예: "부서도 보여줘", "속성 추가해줘" """

    REMOVE_COLUMN = "remove_column"
    """컬럼 제거. 예: "부서는 빼줘", "컬럼 없애줘" """

    MODIFY_COLUMN = "modify_column"
    """컬럼 표현식 수정. 예: "합계로 보여줘", "평균으로" """

    # 집계 관련
    CHANGE_AGGREGATION = "change_aggregation"
    """GROUP BY 변경. 예: "프로젝트별로 한 행으로", "월별로 묶어줘" """

    ADD_AGGREGATION = "add_aggregation"
    """집계 추가. 예: "합계 추가해줘", "평균도 보여줘" """

    REMOVE_AGGREGATION = "remove_aggregation"
    """집계 제거. 예: "상세로 보여줘", "집계 말고" """

    # 필터 관련
    ADD_FILTER = "add_filter"
    """WHERE 조건 추가. 예: "서울만", "2024년만" """

    REMOVE_FILTER = "remove_filter"
    """WHERE 조건 제거. 예: "전체 다", "필터 없이" """

    MODIFY_FILTER = "modify_filter"
    """필터 수정. 예: "서울 말고 부산으로", "2024년을 2025년으로" """

    # 포맷 관련
    CHANGE_FORMAT = "change_format"
    """출력 포맷 변경. 예: "천단위 구분점", "소수점 두자리", "퍼센트로" """

    # 정렬/제한 관련
    CHANGE_SORT = "change_sort"
    """정렬 변경. 예: "매출 순으로", "이름순", "내림차순" """

    ADD_SORT = "add_sort"
    """정렬 추가. 예: "정렬해줘" """

    REMOVE_SORT = "remove_sort"
    """정렬 제거. 예: "정렬 없이" """

    CHANGE_LIMIT = "change_limit"
    """LIMIT 변경. 예: "상위 10개만", "전체 다" """

    # 조인 관련
    ADD_JOIN = "add_join"
    """테이블 조인 추가. 예: "고객 정보도 같이" """

    REMOVE_JOIN = "remove_join"
    """테이블 조인 제거"""

    # 새 질문
    NEW_QUERY = "new_query"
    """완전히 새로운 질문. 이전 맥락과 무관한 질문"""


@dataclass
class ModificationIntent:
    """
    개별 수정 의도.

    사용자의 후속 질문에서 추출된 하나의 수정 의도를 표현합니다.

    Attributes:
        intent_type: 의도 타입 (IntentType enum)
        description: 자연어 설명. 예: "프로젝트 속성(타입, 부서) 추가"
        parameters: 세부 파라미터. 예: {"columns": ["project_type", "department"]}
        confidence: LLM의 추출 신뢰도 (0.0 ~ 1.0)
        turn_number: 이 의도가 추출된 대화 턴 번호
        timestamp: 추출 시각

    Example:
        >>> intent = ModificationIntent(
        ...     intent_type=IntentType.ADD_COLUMN,
        ...     description="프로젝트 타입과 부서 컬럼 추가",
        ...     parameters={"columns": ["project_type", "department"]},
        ...     confidence=0.95
        ... )
    """

    intent_type: IntentType
    description: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0
    turn_number: int = 0
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환 (직렬화용)."""
        return {
            "intent_type": self.intent_type.value,
            "description": self.description,
            "parameters": self.parameters,
            "confidence": self.confidence,
            "turn_number": self.turn_number,
            "timestamp": self.timestamp.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ModificationIntent":
        """딕셔너리에서 생성 (역직렬화용)."""
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)
        elif timestamp is None:
            timestamp = datetime.utcnow()

        return cls(
            intent_type=IntentType(data["intent_type"]),
            description=data.get("description", ""),
            parameters=data.get("parameters", {}),
            confidence=data.get("confidence", 1.0),
            turn_number=data.get("turn_number", 0),
            timestamp=timestamp,
        )

    def __str__(self) -> str:
        return f"[{self.intent_type.value}] {self.description}"


@dataclass
class IntentStack:
    """
    수정 의도 스택.

    대화 세션 내에서 누적된 수정 의도들을 관리합니다.
    새로운 질문이 감지되면 스택이 초기화됩니다.

    Attributes:
        intents: 누적된 수정 의도 목록
        base_query: 수정 체인의 시작 질문
        base_sql: 수정 체인의 시작 SQL
        current_turn: 현재 대화 턴 번호

    Example:
        >>> stack = IntentStack()
        >>> stack.base_query = "25년 매출 프로젝트"
        >>> stack.push(ModificationIntent(
        ...     intent_type=IntentType.ADD_COLUMN,
        ...     description="속성 추가"
        ... ))
        >>> stack.push(ModificationIntent(
        ...     intent_type=IntentType.CHANGE_AGGREGATION,
        ...     description="프로젝트별 한 행으로"
        ... ))
        >>> print(stack.to_context_string())
    """

    intents: List[ModificationIntent] = field(default_factory=list)
    base_query: str = ""
    base_sql: str = ""
    current_turn: int = 0

    def push(self, intent: ModificationIntent) -> None:
        """새 의도를 스택에 추가."""
        intent.turn_number = self.current_turn
        self.intents.append(intent)

    def clear(self) -> None:
        """스택 초기화 (새 질문 시)."""
        self.intents = []
        self.base_query = ""
        self.base_sql = ""

    def is_empty(self) -> bool:
        """스택이 비어있는지 확인."""
        return len(self.intents) == 0

    def get_intents_by_type(self, intent_type: IntentType) -> List[ModificationIntent]:
        """특정 타입의 의도만 조회."""
        return [i for i in self.intents if i.intent_type == intent_type]

    def has_intent_type(self, intent_type: IntentType) -> bool:
        """특정 타입의 의도가 있는지 확인."""
        return any(i.intent_type == intent_type for i in self.intents)

    def get_all_added_columns(self) -> List[str]:
        """ADD_COLUMN 의도에서 추가된 모든 컬럼 목록."""
        columns = []
        for intent in self.get_intents_by_type(IntentType.ADD_COLUMN):
            cols = intent.parameters.get("columns", [])
            if isinstance(cols, list):
                columns.extend(cols)
            elif isinstance(cols, str):
                columns.append(cols)
        return list(set(columns))

    def get_latest_aggregation(self) -> Optional[Dict[str, Any]]:
        """가장 최근의 집계 변경 의도."""
        agg_intents = self.get_intents_by_type(IntentType.CHANGE_AGGREGATION)
        return agg_intents[-1].parameters if agg_intents else None

    def to_context_string(self) -> str:
        """
        LLM 프롬프트용 컨텍스트 문자열 생성.

        SQL 생성 시 이 문자열이 프롬프트에 포함되어
        LLM이 모든 누적 의도를 인식하고 적용할 수 있게 합니다.
        """
        if not self.intents:
            return ""

        lines = [
            "### [CRITICAL] 누적된 사용자 수정 의도 (Accumulated Modification Intents)",
            "",
            "**아래 모든 의도를 SQL에 반드시 반영하세요!**",
            "",
        ]

        for i, intent in enumerate(self.intents, 1):
            lines.append(f"{i}. **[{intent.intent_type.value.upper()}]** {intent.description}")
            if intent.parameters:
                for key, value in intent.parameters.items():
                    if isinstance(value, list):
                        value = ", ".join(str(v) for v in value)
                    lines.append(f"   - {key}: {value}")
            lines.append("")

        lines.extend([
            "---",
            "**[적용 규칙]**",
            "1. 위 기준 SQL을 시작점으로 사용",
            "2. 모든 누적 의도를 순서대로 적용",
            "3. **절대로** 이전에 추가된 컬럼이나 조건을 누락하지 마세요",
            "4. 새 의도가 이전과 충돌하면, 새 의도 우선 + 다른 의도 유지",
            "",
        ])

        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """딕셔너리로 변환 (세션 저장용)."""
        return {
            "intents": [i.to_dict() for i in self.intents],
            "base_query": self.base_query,
            "base_sql": self.base_sql,
            "current_turn": self.current_turn,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IntentStack":
        """딕셔너리에서 생성 (세션 로드용)."""
        if not data:
            return cls()

        stack = cls()
        stack.intents = [
            ModificationIntent.from_dict(i)
            for i in data.get("intents", [])
        ]
        stack.base_query = data.get("base_query", "")
        stack.base_sql = data.get("base_sql", "")
        stack.current_turn = data.get("current_turn", 0)
        return stack

    def to_summary(self) -> str:
        """간단한 요약 문자열 (UI 표시용)."""
        if not self.intents:
            return "없음"

        summaries = []
        for intent in self.intents:
            summaries.append(f"{intent.intent_type.value}: {intent.description[:30]}")
        return " → ".join(summaries)

    def __str__(self) -> str:
        return f"IntentStack({len(self.intents)} intents, base: '{self.base_query[:30]}...')"

    def __repr__(self) -> str:
        return self.__str__()


# 스택 초기화 트리거 키워드
RESET_KEYWORDS = [
    "새로운 질문",
    "새로운 요청",
    "다른 것",
    "다른 질문",
    "처음부터",
    "새로 시작",
    "리셋",
    "초기화",
    "다시 처음부터",
    "new question",
    "different question",
    "start over",
    "reset",
]


def should_reset_by_keywords(user_query: str) -> bool:
    """
    키워드 기반 스택 초기화 판단.

    명시적 초기화 키워드가 질문에 포함되어 있으면 True.
    """
    query_lower = user_query.lower()
    return any(keyword in query_lower for keyword in RESET_KEYWORDS)
