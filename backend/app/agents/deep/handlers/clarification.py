"""
Clarification Handler for Deep Agent V5.
=========================================

사용자 명확화 요청을 처리하는 핸들러입니다.
ask_user 도구가 호출될 때 인터럽트되고, 사용자 응답을 처리합니다.
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class QuestionType(str, Enum):
    """질문 유형."""
    CLARIFICATION = "clarification"  # 모호한 부분 명확화
    CONFIRMATION = "confirmation"    # 해석 확인
    CHOICE = "choice"                # 선택지 중 선택


@dataclass
class ClarificationRequest:
    """명확화 요청 데이터."""
    question_type: QuestionType
    question: str
    options: List[str] = field(default_factory=list)
    context: Optional[str] = None
    thread_id: Optional[str] = None


@dataclass
class ClarificationResponse:
    """명확화 응답 데이터."""
    answered: bool
    answer: Optional[str] = None
    selected_option: Optional[str] = None
    selected_index: Optional[int] = None
    feedback: Optional[str] = None


class ClarificationHandler:
    """
    사용자 명확화 처리 핸들러.

    기능:
    - 명확화 요청 저장 및 관리
    - 사용자 응답 처리
    - 응답 히스토리 관리
    """

    def __init__(self):
        """핸들러 초기화."""
        # 현재 대기 중인 명확화 요청
        self._pending_request: Optional[ClarificationRequest] = None

        # 세션 내 명확화 히스토리
        self._history: List[Dict[str, Any]] = []

    def create_request(
        self,
        question_type: str,
        question: str,
        options: Optional[List[str]] = None,
        context: Optional[str] = None,
        thread_id: Optional[str] = None,
    ) -> ClarificationRequest:
        """
        명확화 요청을 생성합니다.

        Args:
            question_type: 질문 유형
            question: 사용자에게 보여줄 질문
            options: 선택지 목록 (choice 타입일 때)
            context: 질문 맥락
            thread_id: 스레드 ID

        Returns:
            생성된 명확화 요청
        """
        try:
            q_type = QuestionType(question_type)
        except ValueError:
            q_type = QuestionType.CLARIFICATION

        request = ClarificationRequest(
            question_type=q_type,
            question=question,
            options=options or [],
            context=context,
            thread_id=thread_id,
        )

        self._pending_request = request
        logger.info(f"[ClarificationHandler] Created request: type={question_type}, question={question[:50]}...")

        return request

    def process_response(
        self,
        answer: Optional[str] = None,
        selected_index: Optional[int] = None,
        feedback: Optional[str] = None,
    ) -> ClarificationResponse:
        """
        사용자 응답을 처리합니다.

        Args:
            answer: 자유 형식 답변 (clarification, confirmation 타입)
            selected_index: 선택된 옵션 인덱스 (choice 타입)
            feedback: 추가 피드백

        Returns:
            처리된 응답
        """
        if self._pending_request is None:
            logger.warning("[ClarificationHandler] No pending request to process")
            return ClarificationResponse(answered=False, feedback="대기 중인 요청이 없습니다.")

        request = self._pending_request
        response = ClarificationResponse(answered=True)

        if request.question_type == QuestionType.CHOICE:
            # 선택지 기반 응답
            if selected_index is not None and 0 <= selected_index < len(request.options):
                response.selected_index = selected_index
                response.selected_option = request.options[selected_index]
                response.answer = response.selected_option
            elif answer:
                # 자유 입력도 허용
                response.answer = answer
            else:
                response.answered = False
                response.feedback = "선택지를 선택해주세요."

        elif request.question_type == QuestionType.CONFIRMATION:
            # 확인 응답 (yes/no 또는 자유 입력)
            if answer:
                response.answer = answer
                # yes/no 정규화
                lower_answer = answer.lower().strip()
                if lower_answer in ("yes", "y", "네", "예", "확인", "ok", "okay"):
                    response.selected_option = "yes"
                elif lower_answer in ("no", "n", "아니오", "아니요", "취소", "cancel"):
                    response.selected_option = "no"
                else:
                    response.selected_option = answer
            else:
                response.answered = False
                response.feedback = "응답을 입력해주세요."

        else:  # CLARIFICATION
            # 자유 형식 응답
            if answer:
                response.answer = answer
            else:
                response.answered = False
                response.feedback = "응답을 입력해주세요."

        response.feedback = feedback

        # 히스토리에 추가
        if response.answered:
            self._history.append({
                "question_type": request.question_type.value,
                "question": request.question,
                "options": request.options,
                "answer": response.answer,
                "selected_option": response.selected_option,
            })
            logger.info(f"[ClarificationHandler] Response processed: answer={response.answer}")

        # 대기 요청 초기화
        self._pending_request = None

        return response

    def get_pending_request(self) -> Optional[ClarificationRequest]:
        """현재 대기 중인 명확화 요청을 반환합니다."""
        return self._pending_request

    def has_pending_request(self) -> bool:
        """대기 중인 명확화 요청이 있는지 확인합니다."""
        return self._pending_request is not None

    def get_history(self) -> List[Dict[str, Any]]:
        """명확화 히스토리를 반환합니다."""
        return self._history.copy()

    def clear_history(self):
        """명확화 히스토리를 초기화합니다."""
        self._history.clear()

    def cancel_pending(self) -> bool:
        """대기 중인 명확화 요청을 취소합니다."""
        if self._pending_request:
            logger.info("[ClarificationHandler] Pending request cancelled")
            self._pending_request = None
            return True
        return False

    def format_for_resume(self, response: ClarificationResponse) -> Dict[str, Any]:
        """
        에이전트 resume에 사용할 형식으로 변환합니다.

        Args:
            response: 처리된 응답

        Returns:
            에이전트에 전달할 응답 데이터
        """
        return {
            "user_response": response.answer or "",
            "selected_option": response.selected_option,
            "selected_index": response.selected_index,
            "additional_context": response.feedback,
        }


# 싱글톤 인스턴스
_clarification_handler: Optional[ClarificationHandler] = None


def get_clarification_handler() -> ClarificationHandler:
    """명확화 핸들러 싱글톤 인스턴스를 반환합니다."""
    global _clarification_handler
    if _clarification_handler is None:
        _clarification_handler = ClarificationHandler()
    return _clarification_handler


__all__ = [
    "ClarificationHandler",
    "ClarificationRequest",
    "ClarificationResponse",
    "QuestionType",
    "get_clarification_handler",
]
