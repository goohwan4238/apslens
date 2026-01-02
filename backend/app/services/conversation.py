"""
Conversation History Service.
=============================

세션별 대화 히스토리를 관리하는 서비스입니다.

이 서비스는 다음 기능을 제공합니다:
1. 대화 기록 저장 (사용자 질문 + AI 응답 + SQL + 결과)
2. 세션별 대화 기록 조회
3. LLM 프롬프트용 대화 컨텍스트 생성

현재는 인메모리 저장소를 사용하지만,
프로덕션에서는 Redis나 PostgreSQL로 교체할 수 있습니다.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from collections import OrderedDict
import asyncio
import re


def remove_emojis(text: str) -> str:
    """
    텍스트에서 이모지 및 특수 유니코드 문자를 제거합니다.
    Windows cp949 인코딩 에러를 방지합니다.
    """
    if not text:
        return text
    # 이모지 및 특수 유니코드 문자 패턴
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"  # emoticons
        "\U0001F300-\U0001F5FF"  # symbols & pictographs
        "\U0001F680-\U0001F6FF"  # transport & map symbols
        "\U0001F1E0-\U0001F1FF"  # flags (iOS)
        "\U00002702-\U000027B0"  # dingbats
        "\U000024C2-\U0001F251"  # enclosed characters
        "\U0001f926-\U0001f937"  # additional
        "\U00010000-\U0010ffff"  # additional
        "\u2600-\u26FF"          # misc symbols
        "\u2700-\u27BF"          # dingbats
        "\u231A-\u231B"          # watch, hourglass
        "\u23E9-\u23F3"          # media symbols
        "\u23F8-\u23FA"          # media controls
        "\u25AA-\u25AB"          # squares
        "\u25B6\u25C0"           # play buttons
        "\u25FB-\u25FE"          # squares
        "\u2614-\u2615"          # umbrella, hot beverage
        "\u2648-\u2653"          # zodiac
        "\u267F"                 # wheelchair
        "\u2693"                 # anchor
        "\u26A1"                 # high voltage
        "\u26AA-\u26AB"          # circles
        "\u26BD-\u26BE"          # sports
        "\u26C4-\u26C5"          # weather
        "\u26CE"                 # ophiuchus
        "\u26D4"                 # no entry
        "\u26EA"                 # church
        "\u26F2-\u26F3"          # fountain, golf
        "\u26F5"                 # sailboat
        "\u26FA"                 # tent
        "\u26FD"                 # fuel pump
        "\u2702"                 # scissors
        "\u2705"                 # check mark ✅
        "\u2708-\u270D"          # various
        "\u270F"                 # pencil
        "\u2712"                 # black nib
        "\u2714"                 # check mark
        "\u2716"                 # x mark
        "\u271D"                 # latin cross
        "\u2721"                 # star of david
        "\u2728"                 # sparkles
        "\u2733-\u2734"          # symbols
        "\u2744"                 # snowflake
        "\u2747"                 # sparkle
        "\u274C"                 # cross mark ❌
        "\u274E"                 # cross mark
        "\u2753-\u2755"          # question marks
        "\u2757"                 # exclamation
        "\u2763-\u2764"          # hearts
        "\u2795-\u2797"          # math
        "\u27A1"                 # arrow
        "\u27B0"                 # curly loop
        "\u27BF"                 # loop
        "\u2934-\u2935"          # arrows
        "\u2B05-\u2B07"          # arrows
        "\u2B1B-\u2B1C"          # squares
        "\u2B50"                 # star
        "\u2B55"                 # circle
        "\u3030"                 # wavy dash
        "\u303D"                 # part alternation
        "\u3297"                 # circled ideograph
        "\u3299"                 # circled ideograph
        "]+",
        flags=re.UNICODE
    )
    return emoji_pattern.sub('', text)


@dataclass
class ConversationTurn:
    """
    대화의 한 턴(사용자 질문 + AI 응답)을 나타냅니다.

    Attributes:
        user_query: 사용자가 입력한 자연어 질문
        generated_sql: 생성된 SQL 쿼리
        response: AI의 자연어 응답
        result_summary: 쿼리 결과 요약 (행 수, 주요 데이터)
        success: 쿼리 실행 성공 여부
        timestamp: 대화 시간
    """
    user_query: str
    generated_sql: str = ""
    response: str = ""
    result_summary: str = ""
    success: bool = True
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_context_string(self) -> str:
        """
        LLM 프롬프트에 포함할 컨텍스트 문자열을 생성합니다.
        이모지는 Windows cp949 인코딩 문제를 방지하기 위해 제거됩니다.

        Returns:
            대화 턴을 나타내는 문자열

        Example:
            User: 서울 고객 목록 보여줘
            SQL: SELECT * FROM customers WHERE city='서울'
            Result: 5 rows returned
            Response: 서울에 거주하는 5명의 고객을 찾았습니다.
        """
        parts = [f"User: {remove_emojis(self.user_query)}"]

        if self.generated_sql:
            parts.append(f"SQL: {remove_emojis(self.generated_sql)}")

        if self.result_summary:
            parts.append(f"Result: {remove_emojis(self.result_summary)}")

        if self.response:
            parts.append(f"Response: {remove_emojis(self.response)}")

        return "\n".join(parts)


class ConversationHistory:
    """
    세션의 전체 대화 히스토리를 관리합니다.

    Attributes:
        session_id: 세션 식별자
        turns: 대화 턴 목록
        created_at: 세션 생성 시간
        max_turns: 저장할 최대 대화 턴 수 (메모리 관리)
    """

    def __init__(self, session_id: str, max_turns: int = 10):
        self.session_id = session_id
        self.turns: List[ConversationTurn] = []
        self.created_at = datetime.utcnow()
        self.max_turns = max_turns
        self._intent_stack: Dict[str, Any] = {}  # Intent Stack 저장
        self._conversation_state: Dict[str, Any] = {}  # 대화 상태 머신 저장
        self._query_similarity: float = 1.0  # 최근 유사도 저장

    def add_turn(self, turn: ConversationTurn) -> None:
        """
        새로운 대화 턴을 추가합니다.

        max_turns를 초과하면 가장 오래된 턴이 삭제됩니다.
        """
        self.turns.append(turn)

        # 최대 턴 수 초과 시 오래된 것 삭제
        if len(self.turns) > self.max_turns:
            self.turns = self.turns[-self.max_turns:]

    def get_context_for_prompt(self, max_context_turns: int = 5) -> str:
        """
        LLM 프롬프트에 포함할 대화 컨텍스트를 생성합니다.

        Args:
            max_context_turns: 포함할 최대 대화 턴 수

        Returns:
            대화 컨텍스트 문자열

        Example Output:
            ### Previous Conversation:

            [Turn 1]
            User: 서울 고객 목록 보여줘
            SQL: SELECT * FROM customers WHERE city='서울'
            Result: 5 rows returned

            [Turn 2]
            User: 그 중에서 최근 주문한 고객은?
            SQL: SELECT c.* FROM customers c JOIN orders o ON c.id = o.customer_id WHERE c.city='서울' ORDER BY o.order_date DESC
            ...
        """
        if not self.turns:
            return ""

        # 최근 N개 턴만 사용
        recent_turns = self.turns[-max_context_turns:]

        context_parts = ["### Previous Conversation:\n"]

        for i, turn in enumerate(recent_turns, 1):
            context_parts.append(f"[Turn {i}]")
            context_parts.append(turn.to_context_string())
            context_parts.append("")  # 빈 줄로 구분

        return "\n".join(context_parts)

    def get_last_query_context(self) -> Optional[Dict[str, Any]]:
        """
        가장 최근 쿼리의 컨텍스트를 반환합니다.
        이모지는 Windows cp949 인코딩 문제를 방지하기 위해 제거됩니다.

        후속 질문 처리 시 이전 쿼리 결과를 참조하는 데 사용됩니다.

        Returns:
            {
                "user_query": "서울 고객 목록",
                "sql": "SELECT * FROM customers WHERE city='서울'",
                "result_summary": "5 rows returned",
                "success": True
            }
            또는 None (이전 대화가 없는 경우)
        """
        if not self.turns:
            return None

        last_turn = self.turns[-1]
        return {
            "user_query": remove_emojis(last_turn.user_query),
            "sql": remove_emojis(last_turn.generated_sql),
            "result_summary": remove_emojis(last_turn.result_summary),
            "success": last_turn.success,
        }

    def get_last_successful_query_context(self) -> Optional[Dict[str, Any]]:
        """
        가장 최근 성공한 쿼리의 컨텍스트를 반환합니다.
        이모지는 Windows cp949 인코딩 문제를 방지하기 위해 제거됩니다.

        실패한 쿼리를 건너뛰고 마지막으로 성공한 쿼리를 찾습니다.
        사용자가 "이전 성공한 쿼리 기준으로 수정해줘" 같은 요청을 할 때 사용됩니다.

        Returns:
            성공한 쿼리 컨텍스트 또는 None
        """
        if not self.turns:
            return None

        # 역순으로 탐색하여 성공한 쿼리 찾기
        for turn in reversed(self.turns):
            if turn.success and turn.generated_sql:
                return {
                    "user_query": remove_emojis(turn.user_query),
                    "sql": remove_emojis(turn.generated_sql),
                    "result_summary": remove_emojis(turn.result_summary),
                    "success": True,
                }

        return None

    def get_recent_queries_context(self, max_queries: int = 3) -> List[Dict[str, Any]]:
        """
        최근 쿼리들의 컨텍스트를 반환합니다 (성공/실패 모두 포함).
        이모지는 Windows cp949 인코딩 문제를 방지하기 위해 제거됩니다.

        Args:
            max_queries: 반환할 최대 쿼리 수

        Returns:
            최근 쿼리 컨텍스트 리스트 (최신순)
        """
        if not self.turns:
            return []

        recent = []
        for turn in reversed(self.turns[-max_queries:]):
            recent.append({
                "user_query": remove_emojis(turn.user_query),
                "sql": remove_emojis(turn.generated_sql),
                "result_summary": remove_emojis(turn.result_summary),
                "success": turn.success,
            })

        return recent

    # ========================================
    # Intent Stack 관련 메서드
    # ========================================
    def get_intent_stack(self) -> Dict[str, Any]:
        """
        현재 저장된 Intent Stack을 반환합니다.

        Returns:
            Intent Stack 딕셔너리 또는 빈 딕셔너리
        """
        return self._intent_stack.copy() if self._intent_stack else {}

    def set_intent_stack(self, intent_stack: Dict[str, Any]) -> None:
        """
        Intent Stack을 저장합니다.

        Args:
            intent_stack: IntentStack.to_dict()로 생성된 딕셔너리
        """
        self._intent_stack = intent_stack.copy() if intent_stack else {}

    def clear_intent_stack(self) -> None:
        """Intent Stack을 초기화합니다."""
        self._intent_stack = {}

    def get_intent_stack_summary(self) -> str:
        """
        Intent Stack의 간단한 요약을 반환합니다 (UI 표시용).

        Returns:
            의도 목록을 간단히 표현한 문자열
        """
        if not self._intent_stack or not self._intent_stack.get("intents"):
            return "없음"

        summaries = []
        for intent in self._intent_stack.get("intents", []):
            intent_type = intent.get("intent_type", "unknown")
            description = intent.get("description", "")[:30]
            summaries.append(f"{intent_type}: {description}")

        return " → ".join(summaries) if summaries else "없음"

    # ========================================
    # 대화 상태 머신 관련 메서드 (Phase 2)
    # ========================================
    def get_conversation_state(self) -> Dict[str, Any]:
        """
        현재 저장된 대화 상태를 반환합니다.

        Returns:
            ConversationStateMachine.to_dict()로 생성된 딕셔너리
            저장된 상태가 없으면 기본 INITIAL 상태 구조 반환
        """
        if self._conversation_state:
            return self._conversation_state.copy()
        # 빈 dict 대신 기본 상태 구조 반환 (from_dict()에서 올바르게 파싱되도록)
        return {
            "current_state": "initial",
            "state_history": [],
            "turn_count": 0,
            "label": "새 대화",
            "color": "gray",
        }

    def set_conversation_state(self, state: Dict[str, Any]) -> None:
        """
        대화 상태를 저장합니다.

        Args:
            state: ConversationStateMachine.to_dict()로 생성된 딕셔너리
        """
        self._conversation_state = state.copy() if state else {}

    def get_query_similarity(self) -> float:
        """
        최근 쿼리 유사도를 반환합니다.

        Returns:
            0.0 ~ 1.0 사이의 유사도 값
        """
        return self._query_similarity

    def set_query_similarity(self, similarity: float) -> None:
        """
        쿼리 유사도를 저장합니다.

        Args:
            similarity: 0.0 ~ 1.0 사이의 유사도 값
        """
        self._query_similarity = max(0.0, min(1.0, similarity))

    def get_state_summary(self) -> Dict[str, Any]:
        """
        UI 표시용 상태 요약을 반환합니다.

        Returns:
            {
                "state": "탐색중",
                "color": "blue",
                "similarity": 0.85,
                "intent_count": 2
            }
        """
        state_info = self._conversation_state
        return {
            "state": state_info.get("label", "새 대화"),
            "color": state_info.get("color", "gray"),
            "similarity": self._query_similarity,
            "intent_count": len(self._intent_stack.get("intents", [])),
        }


class ConversationStore:
    """
    모든 세션의 대화 히스토리를 저장하는 싱글톤 저장소.

    현재 구현: 인메모리 저장소 (애플리케이션 재시작 시 초기화됨)
    프로덕션 권장: Redis 또는 PostgreSQL

    비동기 환경(FastAPI)에서 안전하게 동작하도록 asyncio.Lock을 사용합니다.
    """

    _instance = None
    _init_lock = asyncio.Lock()
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        # __init__은 여러 번 호출될 수 있으므로 _setup에서 초기화
        pass

    def _setup(self):
        """동기 초기화 - 첫 접근 시 호출"""
        if not hasattr(self, '_sessions'):
            self._sessions: OrderedDict[str, ConversationHistory] = OrderedDict()
            self._max_sessions = 1000
            self._session_lock = asyncio.Lock()

    async def get_or_create(self, session_id: str) -> ConversationHistory:
        """
        세션 ID로 대화 히스토리를 가져오거나 새로 생성합니다.

        Args:
            session_id: 세션 식별자

        Returns:
            ConversationHistory 인스턴스
        """
        self._setup()
        async with self._session_lock:
            if session_id in self._sessions:
                # 접근 시 맨 뒤로 이동 (LRU)
                self._sessions.move_to_end(session_id)
                return self._sessions[session_id]

            # 새 세션 생성
            history = ConversationHistory(session_id)
            self._sessions[session_id] = history

            # 최대 세션 수 초과 시 가장 오래된 세션 삭제
            if len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)

            return history

    async def get(self, session_id: str) -> Optional[ConversationHistory]:
        """
        세션 ID로 대화 히스토리를 가져옵니다.

        Args:
            session_id: 세션 식별자

        Returns:
            ConversationHistory 또는 None (세션이 없는 경우)
        """
        self._setup()
        async with self._session_lock:
            return self._sessions.get(session_id)

    async def delete(self, session_id: str) -> bool:
        """
        세션을 삭제합니다.

        Args:
            session_id: 세션 식별자

        Returns:
            삭제 성공 여부
        """
        self._setup()
        async with self._session_lock:
            if session_id in self._sessions:
                del self._sessions[session_id]
                return True
            return False

    async def clear_all(self) -> None:
        """모든 세션을 삭제합니다."""
        self._setup()
        async with self._session_lock:
            self._sessions.clear()


# 싱글톤 인스턴스 접근 함수
def get_conversation_store() -> ConversationStore:
    """
    대화 저장소 싱글톤 인스턴스를 반환합니다.

    Example:
        store = get_conversation_store()
        history = store.get_or_create("session-123")
        history.add_turn(ConversationTurn(
            user_query="서울 고객 목록 보여줘",
            generated_sql="SELECT * FROM customers WHERE city='서울'",
            response="5명의 고객을 찾았습니다."
        ))
    """
    return ConversationStore()


def create_result_summary(query_result: Dict[str, Any]) -> str:
    """
    쿼리 결과를 요약 문자열로 변환합니다.

    Args:
        query_result: 쿼리 실행 결과 딕셔너리

    Returns:
        요약 문자열

    Example:
        >>> create_result_summary({"row_count": 5, "columns": [{"name": "id"}, {"name": "name"}]})
        "5 rows returned with columns: id, name"
    """
    row_count = query_result.get("row_count", 0)
    columns = query_result.get("columns", [])

    column_names = [c.get("name", str(c)) if isinstance(c, dict) else str(c) for c in columns[:5]]
    column_str = ", ".join(column_names)

    if len(columns) > 5:
        column_str += f" (and {len(columns) - 5} more)"

    return f"{row_count} rows returned with columns: {column_str}"
