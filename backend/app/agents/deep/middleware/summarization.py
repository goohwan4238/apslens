"""
Summarization Middleware.
=========================

컨텍스트 길이가 임계값을 초과하면 대화를 요약하는 Middleware입니다.

기능:
- 토큰 수 추적
- 임계값 초과 시 자동 요약
- 요약 이력 관리

Usage:
    >>> middleware = SummarizationMiddleware(threshold=100_000)
    >>> # before_agent에서 토큰 수 체크
    >>> # wrap_model_call에서 컨텍스트 압축
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.agents.deep.middleware.base import BaseMiddleware

logger = logging.getLogger(__name__)


class SummarizationMiddleware(BaseMiddleware):
    """
    Summarization Middleware.

    대화 컨텍스트가 너무 길어지면 자동으로 요약합니다.
    Deep Agents harness의 Context Management 패턴을 구현합니다.

    Attributes:
        threshold: 요약 시작 토큰 수 (기본: 100,000)
        summary_max_tokens: 요약 최대 토큰 수 (기본: 2,000)
        preserve_recent_turns: 최근 유지할 턴 수 (기본: 3)
    """

    # 대략적인 토큰 추정 (영어: ~4자/토큰, 한글: ~2자/토큰)
    CHARS_PER_TOKEN_EN = 4
    CHARS_PER_TOKEN_KO = 2

    def __init__(
        self,
        threshold: int = 100_000,
        summary_max_tokens: int = 2_000,
        preserve_recent_turns: int = 3,
    ):
        """
        SummarizationMiddleware 초기화.

        Args:
            threshold: 요약 시작 토큰 수 (기본: 100,000)
            summary_max_tokens: 요약 최대 토큰 수 (기본: 2,000)
            preserve_recent_turns: 요약에서 제외할 최근 턴 수 (기본: 3)
        """
        self.threshold = threshold
        self.summary_max_tokens = summary_max_tokens
        self.preserve_recent_turns = preserve_recent_turns

    @property
    def name(self) -> str:
        """Middleware 이름."""
        return "summarization"

    @property
    def system_prompt_addition(self) -> str:
        """시스템 프롬프트 추가."""
        return """
## Context Management
The system automatically manages conversation context:
- Long conversations are summarized to preserve important information
- Recent exchanges are kept in full detail
- Previous context is available as a summary

If you need to reference earlier information, check the conversation_summary field.
"""

    @property
    def state_schema_additions(self) -> Dict[str, Any]:
        """상태 스키마 추가."""
        return {
            "conversation_summary": "",
            "total_tokens_used": 0,
            "summarization_count": 0,
        }

    def estimate_tokens(self, text: str) -> int:
        """
        텍스트의 토큰 수를 추정합니다.

        한글과 영어를 구분하여 대략적으로 계산합니다.

        Args:
            text: 토큰 수를 추정할 텍스트

        Returns:
            추정 토큰 수
        """
        if not text:
            return 0

        # 한글 문자 수
        korean_chars = sum(1 for c in text if '\uac00' <= c <= '\ud7af')
        # 영어 및 기타 문자 수
        other_chars = len(text) - korean_chars

        # 토큰 수 추정
        korean_tokens = korean_chars / self.CHARS_PER_TOKEN_KO
        other_tokens = other_chars / self.CHARS_PER_TOKEN_EN

        return int(korean_tokens + other_tokens)

    def estimate_state_tokens(self, state: Dict[str, Any]) -> int:
        """
        상태의 총 토큰 수를 추정합니다.

        Args:
            state: 에이전트 상태

        Returns:
            추정 토큰 수
        """
        total = 0

        # 메시지 히스토리
        messages = state.get("messages", [])
        for msg in messages:
            if isinstance(msg, dict):
                content = msg.get("content", "")
            elif hasattr(msg, "content"):
                content = msg.content
            else:
                content = str(msg)
            total += self.estimate_tokens(str(content))

        # 대화 컨텍스트
        total += self.estimate_tokens(state.get("conversation_context", ""))

        # 스키마 컨텍스트
        total += self.estimate_tokens(state.get("schema_context", ""))

        # 기존 요약
        total += self.estimate_tokens(state.get("conversation_summary", ""))

        return total

    def should_summarize(self, state: Dict[str, Any]) -> bool:
        """
        요약이 필요한지 확인합니다.

        Args:
            state: 에이전트 상태

        Returns:
            요약 필요 여부
        """
        current_tokens = self.estimate_state_tokens(state)
        return current_tokens > self.threshold

    def create_summary_prompt(self, state: Dict[str, Any]) -> str:
        """
        요약 프롬프트를 생성합니다.

        Args:
            state: 에이전트 상태

        Returns:
            요약 요청 프롬프트
        """
        conversation_context = state.get("conversation_context", "")
        existing_summary = state.get("conversation_summary", "")

        prompt = f"""Please summarize the following conversation context concisely.
Focus on:
1. User's main goals and interests
2. Key data/tables that were queried
3. Important results and insights
4. Any ongoing context for follow-up questions

Keep the summary under {self.summary_max_tokens} tokens.

"""
        if existing_summary:
            prompt += f"Previous Summary:\n{existing_summary}\n\n"

        prompt += f"Conversation to Summarize:\n{conversation_context}"

        return prompt

    async def before_agent(
        self,
        state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        에이전트 실행 전 토큰 수 체크.

        임계값 초과 시 요약이 필요함을 표시합니다.
        """
        current_tokens = self.estimate_state_tokens(state)

        return {
            "total_tokens_used": current_tokens,
        }

    async def wrap_model_call(
        self,
        state: Dict[str, Any],
        model_input: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        모델 호출 전 컨텍스트 관리.

        토큰 수가 임계값을 초과하면 요약을 수행합니다.
        """
        if not self.should_summarize(state):
            return model_input, None

        # 요약 필요 - 로깅 및 상태 업데이트
        logger.info(
            f"Summarization triggered: {state.get('total_tokens_used', 0)} tokens "
            f"exceeds threshold {self.threshold}"
        )

        # 실제 요약은 별도 LLM 호출이 필요함
        # 여기서는 상태만 업데이트하고, 실제 요약은 에이전트가 처리
        state_update = {
            "summarization_count": state.get("summarization_count", 0) + 1,
        }

        # 오래된 컨텍스트 정리 (간단한 휴리스틱)
        messages = state.get("messages", [])
        if len(messages) > self.preserve_recent_turns * 2:
            # 최근 턴만 유지하고 나머지는 요약에 포함
            preserved_messages = messages[-(self.preserve_recent_turns * 2):]

            # 요약할 메시지들 추출
            to_summarize = messages[:-(self.preserve_recent_turns * 2)]
            summary_text = self._create_message_summary(to_summarize)

            state_update["conversation_summary"] = (
                state.get("conversation_summary", "") + "\n\n" + summary_text
            ).strip()

            # 모델 입력에서 메시지 조정 (구현 세부사항은 LangGraph에 따라 다름)
            logger.info(f"Summarized {len(to_summarize)} messages, keeping {len(preserved_messages)}")

        return model_input, state_update

    def _create_message_summary(self, messages: List[Any]) -> str:
        """
        메시지들을 간단히 요약합니다.

        실제 운영에서는 LLM을 사용하여 더 정교한 요약을 생성합니다.

        Args:
            messages: 요약할 메시지 목록

        Returns:
            요약 텍스트
        """
        summary_parts = []
        timestamp = datetime.utcnow().isoformat()

        for i, msg in enumerate(messages):
            if isinstance(msg, dict):
                role = msg.get("role", "unknown")
                content = msg.get("content", "")[:200]  # 처음 200자만
            elif hasattr(msg, "type") and hasattr(msg, "content"):
                role = msg.type
                content = str(msg.content)[:200]
            else:
                role = "unknown"
                content = str(msg)[:200]

            if content:
                summary_parts.append(f"[{role}]: {content}...")

        if summary_parts:
            return f"[Summary at {timestamp}]\n" + "\n".join(summary_parts[:10])

        return ""


# 싱글톤 인스턴스
_summarization_middleware: Optional[SummarizationMiddleware] = None


def get_summarization_middleware(
    threshold: int = 100_000,
    summary_max_tokens: int = 2_000,
    preserve_recent_turns: int = 3,
) -> SummarizationMiddleware:
    """
    Summarization Middleware 인스턴스를 반환합니다.
    """
    global _summarization_middleware
    if _summarization_middleware is None:
        _summarization_middleware = SummarizationMiddleware(
            threshold=threshold,
            summary_max_tokens=summary_max_tokens,
            preserve_recent_turns=preserve_recent_turns,
        )
    return _summarization_middleware
