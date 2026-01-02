"""대화 상태 머신 (Conversation State Machine).

사용자와의 대화 흐름을 추적하고 상태 전이를 관리합니다.
NEW_QUERY 판단에 상태 기반 휴리스틱을 제공합니다.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class ConversationState(str, Enum):
    """대화 상태 정의."""

    INITIAL = "initial"  # 초기 상태 (새 대화 시작)
    DATA_EXPLORATION = "data_exploration"  # 데이터 탐색 중
    RESULT_REFINEMENT = "result_refinement"  # 결과 수정/정제 중
    COMPARISON = "comparison"  # 비교 분석 중
    EXPORT = "export"  # 내보내기/요약 중


# 상태별 한글 레이블 (Frontend 표시용)
STATE_LABELS: Dict[ConversationState, str] = {
    ConversationState.INITIAL: "새 대화",
    ConversationState.DATA_EXPLORATION: "탐색중",
    ConversationState.RESULT_REFINEMENT: "정제중",
    ConversationState.COMPARISON: "비교중",
    ConversationState.EXPORT: "내보내기",
}

# 상태별 색상 클래스 (Frontend 스타일용)
STATE_COLORS: Dict[ConversationState, str] = {
    ConversationState.INITIAL: "gray",
    ConversationState.DATA_EXPLORATION: "blue",
    ConversationState.RESULT_REFINEMENT: "green",
    ConversationState.COMPARISON: "purple",
    ConversationState.EXPORT: "indigo",
}


@dataclass
class StateTransition:
    """상태 전이 결과."""

    from_state: ConversationState
    to_state: ConversationState
    should_clear_stack: bool
    reason: str


@dataclass
class ConversationStateMachine:
    """대화 상태 머신.

    사용자의 대화 흐름을 추적하고 상태 전이를 관리합니다.
    Intent Stack 초기화 여부 결정에 활용됩니다.
    """

    current_state: ConversationState = ConversationState.INITIAL
    state_history: List[ConversationState] = field(default_factory=list)
    turn_count: int = 0

    def transition(
        self,
        intent_type: Optional[str],
        is_new_query_llm: bool,
        semantic_similarity: float,
        similarity_threshold: float = 0.5,
        similarity_threshold_hard: float = 0.3,
    ) -> StateTransition:
        """
        상태 전이를 결정합니다.

        Args:
            intent_type: 추출된 주요 Intent 타입 (예: "add_column", "change_aggregation")
            is_new_query_llm: LLM이 판단한 새 질문 여부
            semantic_similarity: 의미론적 유사도 (0.0 ~ 1.0)
            similarity_threshold: NEW_QUERY 후보 임계값
            similarity_threshold_hard: 강제 NEW_QUERY 임계값

        Returns:
            StateTransition with should_clear_stack flag
        """
        from_state = self.current_state
        self.turn_count += 1

        # 이전 상태 기록
        self.state_history.append(from_state)

        # === 전이 규칙 적용 ===

        # 규칙 1: 극히 낮은 유사도 → 무조건 새 질문
        if semantic_similarity < similarity_threshold_hard:
            self.current_state = ConversationState.INITIAL
            return StateTransition(
                from_state=from_state,
                to_state=ConversationState.INITIAL,
                should_clear_stack=True,
                reason=f"극히 낮은 유사도 ({semantic_similarity:.2f} < {similarity_threshold_hard})",
            )

        # 규칙 2: LLM이 새 질문으로 판단 + 낮은 유사도 → 새 질문
        if is_new_query_llm and semantic_similarity < similarity_threshold:
            self.current_state = ConversationState.INITIAL
            return StateTransition(
                from_state=from_state,
                to_state=ConversationState.INITIAL,
                should_clear_stack=True,
                reason=f"LLM 판단 + 낮은 유사도 ({semantic_similarity:.2f})",
            )

        # 규칙 3: Intent 타입 기반 상태 전이
        if intent_type:
            intent_lower = intent_type.lower()

            # 결과 정제 관련 Intent
            if intent_lower in [
                "add_column",
                "remove_column",
                "change_aggregation",
                "add_filter",
                "change_format",
                "change_sort",
                "change_limit",
            ]:
                self.current_state = ConversationState.RESULT_REFINEMENT
                return StateTransition(
                    from_state=from_state,
                    to_state=ConversationState.RESULT_REFINEMENT,
                    should_clear_stack=False,
                    reason=f"결과 정제 Intent: {intent_type}",
                )

            # 비교 분석 관련 Intent
            if intent_lower in ["compare", "comparison", "diff", "versus"]:
                self.current_state = ConversationState.COMPARISON
                return StateTransition(
                    from_state=from_state,
                    to_state=ConversationState.COMPARISON,
                    should_clear_stack=False,
                    reason=f"비교 분석 Intent: {intent_type}",
                )

            # 내보내기 관련 Intent
            if intent_lower in ["export", "download", "save", "summary"]:
                self.current_state = ConversationState.EXPORT
                return StateTransition(
                    from_state=from_state,
                    to_state=ConversationState.EXPORT,
                    should_clear_stack=False,
                    reason=f"내보내기 Intent: {intent_type}",
                )

            # 새 질문 Intent
            if intent_lower == "new_query":
                self.current_state = ConversationState.INITIAL
                return StateTransition(
                    from_state=from_state,
                    to_state=ConversationState.INITIAL,
                    should_clear_stack=True,
                    reason="NEW_QUERY Intent",
                )

        # 규칙 4: LLM이 새 질문으로 판단했지만 유사도가 높은 경우 → 데이터 탐색
        if is_new_query_llm:
            self.current_state = ConversationState.DATA_EXPLORATION
            return StateTransition(
                from_state=from_state,
                to_state=ConversationState.DATA_EXPLORATION,
                should_clear_stack=True,
                reason="새 데이터 탐색 (LLM 판단, 높은 유사도)",
            )

        # 규칙 5: 기본 유지 (현재 상태 계속)
        # INITIAL 상태에서 첫 질문이면 DATA_EXPLORATION으로 전이
        if from_state == ConversationState.INITIAL:
            self.current_state = ConversationState.DATA_EXPLORATION
            return StateTransition(
                from_state=from_state,
                to_state=ConversationState.DATA_EXPLORATION,
                should_clear_stack=False,
                reason="초기 데이터 탐색 시작",
            )

        # 상태 유지
        return StateTransition(
            from_state=from_state,
            to_state=self.current_state,
            should_clear_stack=False,
            reason="상태 유지 (연속 대화)",
        )

    def reset(self) -> None:
        """상태 머신을 초기 상태로 리셋합니다."""
        self.current_state = ConversationState.INITIAL
        self.state_history = []
        self.turn_count = 0

    def get_label(self) -> str:
        """현재 상태의 한글 레이블을 반환합니다."""
        return STATE_LABELS.get(self.current_state, "알 수 없음")

    def get_color(self) -> str:
        """현재 상태의 색상 클래스를 반환합니다."""
        return STATE_COLORS.get(self.current_state, "gray")

    def to_dict(self) -> Dict[str, Any]:
        """상태 머신을 딕셔너리로 직렬화합니다."""
        return {
            "current_state": self.current_state.value,
            "state_history": [s.value for s in self.state_history],
            "turn_count": self.turn_count,
            "label": self.get_label(),
            "color": self.get_color(),
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "ConversationStateMachine":
        """딕셔너리에서 상태 머신을 복원합니다."""
        # 주의: {} (빈 dict)는 유효한 초기 상태이므로 None만 체크
        if data is None:
            return cls()

        machine = cls()
        try:
            machine.current_state = ConversationState(
                data.get("current_state", "initial")
            )
            machine.state_history = [
                ConversationState(s) for s in data.get("state_history", [])
            ]
            machine.turn_count = data.get("turn_count", 0)
        except (ValueError, KeyError):
            # 잘못된 데이터면 기본값 사용
            pass

        return machine
