"""
BaseMiddleware Abstract Class.

모든 Middleware가 상속해야 하는 기본 추상 클래스입니다.
AgentMiddleware Protocol의 기본 구현을 제공합니다.

Example:
    class TodoListMiddleware(BaseMiddleware):
        @property
        def name(self) -> str:
            return "todo_list"

        @property
        def tools(self) -> List[BaseTool]:
            return [self._write_todos_tool(), self._read_todos_tool()]
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.tools import BaseTool


class BaseMiddleware(ABC):
    """
    Middleware 기본 추상 클래스.

    모든 Middleware는 이 클래스를 상속하고 필요한 메서드를 오버라이드합니다.
    기본 구현은 아무 동작도 하지 않는 패스스루(pass-through)입니다.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """
        Middleware 고유 식별자.

        Returns:
            Middleware 이름
        """
        pass

    @property
    def tools(self) -> List[BaseTool]:
        """
        이 Middleware가 제공하는 도구 목록.

        기본값: 빈 리스트

        Returns:
            BaseTool 인스턴스 목록
        """
        return []

    @property
    def state_schema_additions(self) -> Dict[str, Any]:
        """
        에이전트 상태에 추가할 필드 정의.

        기본값: 빈 딕셔너리

        Returns:
            필드명과 기본값의 딕셔너리
        """
        return {}

    @property
    def system_prompt_addition(self) -> str:
        """
        시스템 프롬프트에 추가할 지시사항.

        기본값: 빈 문자열

        Returns:
            시스템 프롬프트에 추가될 문자열
        """
        return ""

    async def before_agent(
        self,
        state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        에이전트 실행 전 호출.

        기본 구현: 아무것도 하지 않음

        Args:
            state: 현재 에이전트 상태
            config: 실행 설정

        Returns:
            None (상태 변경 없음)
        """
        return None

    async def wrap_model_call(
        self,
        state: Dict[str, Any],
        model_input: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        모델 호출 전 래핑.

        기본 구현: 입력을 그대로 통과

        Args:
            state: 현재 에이전트 상태
            model_input: 모델에 전달될 입력

        Returns:
            (원본 입력, None)
        """
        return model_input, None

    async def wrap_tool_call(
        self,
        state: Dict[str, Any],
        tool_name: str,
        tool_input: Any,
        tool_output: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        도구 실행 후 래핑.

        기본 구현: 출력을 그대로 통과

        Args:
            state: 현재 에이전트 상태
            tool_name: 실행된 도구 이름
            tool_input: 도구에 전달된 입력
            tool_output: 도구 실행 결과

        Returns:
            (원본 출력, None)
        """
        return tool_output, None


class MiddlewareStack:
    """
    Middleware 스택 관리자.

    여러 Middleware를 순서대로 적용하고 관리합니다.
    """

    def __init__(self, middlewares: Optional[List[BaseMiddleware]] = None):
        """
        Args:
            middlewares: Middleware 인스턴스 목록 (적용 순서대로)
        """
        self._middlewares: List[BaseMiddleware] = middlewares or []

    def add(self, middleware: BaseMiddleware) -> "MiddlewareStack":
        """
        Middleware를 스택에 추가.

        Args:
            middleware: 추가할 Middleware

        Returns:
            self (체이닝 지원)
        """
        self._middlewares.append(middleware)
        return self

    def remove(self, name: str) -> "MiddlewareStack":
        """
        이름으로 Middleware 제거.

        Args:
            name: 제거할 Middleware 이름

        Returns:
            self (체이닝 지원)
        """
        self._middlewares = [m for m in self._middlewares if m.name != name]
        return self

    def get(self, name: str) -> Optional[BaseMiddleware]:
        """
        이름으로 Middleware 조회.

        Args:
            name: 찾을 Middleware 이름

        Returns:
            Middleware 인스턴스 또는 None
        """
        for m in self._middlewares:
            if m.name == name:
                return m
        return None

    @property
    def middlewares(self) -> List[BaseMiddleware]:
        """등록된 Middleware 목록."""
        return self._middlewares.copy()

    def collect_tools(self) -> List[BaseTool]:
        """
        모든 Middleware의 도구를 수집.

        Returns:
            모든 Middleware가 제공하는 도구 목록
        """
        tools = []
        for middleware in self._middlewares:
            tools.extend(middleware.tools)
        return tools

    def collect_state_schema(self) -> Dict[str, Any]:
        """
        모든 Middleware의 상태 스키마를 수집.

        Returns:
            병합된 상태 스키마
        """
        schema = {}
        for middleware in self._middlewares:
            schema.update(middleware.state_schema_additions)
        return schema

    def build_system_prompt(self, base_prompt: str = "") -> str:
        """
        시스템 프롬프트 구성.

        Args:
            base_prompt: 기본 시스템 프롬프트

        Returns:
            Middleware 지시사항이 추가된 전체 시스템 프롬프트
        """
        prompt_parts = [base_prompt] if base_prompt else []

        for middleware in self._middlewares:
            addition = middleware.system_prompt_addition
            if addition:
                prompt_parts.append(f"\n## {middleware.name.replace('_', ' ').title()}\n{addition}")

        return "\n".join(prompt_parts)

    async def run_before_agent(
        self,
        state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        모든 Middleware의 before_agent 실행.

        Args:
            state: 현재 에이전트 상태
            config: 실행 설정

        Returns:
            업데이트된 상태
        """
        current_state = state.copy()

        for middleware in self._middlewares:
            update = await middleware.before_agent(current_state, config)
            if update:
                current_state.update(update)

        return current_state

    async def run_wrap_model_call(
        self,
        state: Dict[str, Any],
        model_input: Any,
    ) -> Tuple[Any, Dict[str, Any]]:
        """
        모든 Middleware의 wrap_model_call 실행.

        Args:
            state: 현재 에이전트 상태
            model_input: 모델에 전달될 입력

        Returns:
            (수정된 입력, 상태 업데이트)
        """
        current_input = model_input
        state_updates = {}

        for middleware in self._middlewares:
            current_input, update = await middleware.wrap_model_call(state, current_input)
            if update:
                state_updates.update(update)

        return current_input, state_updates

    async def run_wrap_tool_call(
        self,
        state: Dict[str, Any],
        tool_name: str,
        tool_input: Any,
        tool_output: Any,
    ) -> Tuple[Any, Dict[str, Any]]:
        """
        모든 Middleware의 wrap_tool_call 실행.

        Args:
            state: 현재 에이전트 상태
            tool_name: 실행된 도구 이름
            tool_input: 도구에 전달된 입력
            tool_output: 도구 실행 결과

        Returns:
            (수정된 출력, 상태 업데이트)
        """
        current_output = tool_output
        state_updates = {}

        for middleware in self._middlewares:
            current_output, update = await middleware.wrap_tool_call(
                state, tool_name, tool_input, current_output
            )
            if update:
                state_updates.update(update)

        return current_output, state_updates
