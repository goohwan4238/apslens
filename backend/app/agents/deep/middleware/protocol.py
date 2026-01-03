"""
AgentMiddleware Protocol Definition.

LangChain Deep Agents harness의 Middleware 패턴을 정의합니다.

Middleware는 다음 기능을 제공할 수 있습니다:
1. 도구(Tools) 주입
2. 모델 호출 래핑 (전/후 처리)
3. 도구 호출 래핑 (전/후 처리)
4. 에이전트 상태 확장
5. 시스템 프롬프트 추가

Example:
    class MyMiddleware:
        @property
        def name(self) -> str:
            return "my_middleware"

        @property
        def tools(self) -> List[BaseTool]:
            return [my_tool]

        async def wrap_tool_call(self, state, tool_name, tool_input, tool_output):
            # 도구 실행 후 결과 변환
            return modified_output, state_update
"""

from typing import Any, Dict, List, Optional, Protocol, Tuple, runtime_checkable

from langchain_core.tools import BaseTool


@runtime_checkable
class AgentMiddleware(Protocol):
    """
    Agent Middleware Protocol.

    Deep Agents harness 패턴을 따르는 Middleware 인터페이스입니다.
    모든 Middleware는 이 Protocol을 구현해야 합니다.
    """

    @property
    def name(self) -> str:
        """
        Middleware 고유 식별자.

        Returns:
            Middleware 이름 (예: "todo_list", "human_in_the_loop")
        """
        ...

    @property
    def tools(self) -> List[BaseTool]:
        """
        이 Middleware가 제공하는 도구 목록.

        Returns:
            BaseTool 인스턴스 목록
        """
        ...

    @property
    def state_schema_additions(self) -> Dict[str, Any]:
        """
        에이전트 상태에 추가할 필드 정의.

        Returns:
            필드명과 기본값의 딕셔너리
            예: {"todos": [], "current_plan": ""}
        """
        ...

    @property
    def system_prompt_addition(self) -> str:
        """
        시스템 프롬프트에 추가할 지시사항.

        Returns:
            시스템 프롬프트에 추가될 문자열
        """
        ...

    async def before_agent(
        self,
        state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        에이전트 실행 전 호출.

        Args:
            state: 현재 에이전트 상태
            config: 실행 설정

        Returns:
            상태 업데이트가 필요하면 딕셔너리, 없으면 None
        """
        ...

    async def wrap_model_call(
        self,
        state: Dict[str, Any],
        model_input: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        모델 호출 전 래핑.

        Args:
            state: 현재 에이전트 상태
            model_input: 모델에 전달될 입력

        Returns:
            (수정된 입력, 상태 업데이트 또는 None)
        """
        ...

    async def wrap_tool_call(
        self,
        state: Dict[str, Any],
        tool_name: str,
        tool_input: Any,
        tool_output: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        도구 실행 후 래핑.

        Args:
            state: 현재 에이전트 상태
            tool_name: 실행된 도구 이름
            tool_input: 도구에 전달된 입력
            tool_output: 도구 실행 결과

        Returns:
            (수정된 출력, 상태 업데이트 또는 None)
        """
        ...


class MiddlewareConfig:
    """
    Middleware 설정 컨테이너.

    각 Middleware의 활성화 여부와 옵션을 관리합니다.
    """

    def __init__(
        self,
        enable_planning: bool = True,
        enable_filesystem: bool = False,
        enable_summarization: bool = True,
        interrupt_on: Optional[List[str]] = None,
        auto_approve_safe: bool = False,
        summarization_threshold: int = 100_000,
        workspace_path: str = "/exports",
    ):
        """
        Args:
            enable_planning: TodoListMiddleware 활성화
            enable_filesystem: FilesystemMiddleware 활성화
            enable_summarization: SummarizationMiddleware 활성화
            interrupt_on: 승인이 필요한 도구 목록 (예: ["query_execute"])
            auto_approve_safe: 안전한 쿼리 자동 승인
            summarization_threshold: 압축 시작 토큰 수
            workspace_path: 파일 작업 기본 경로
        """
        self.enable_planning = enable_planning
        self.enable_filesystem = enable_filesystem
        self.enable_summarization = enable_summarization
        self.interrupt_on = interrupt_on or ["query_execute"]
        self.auto_approve_safe = auto_approve_safe
        self.summarization_threshold = summarization_threshold
        self.workspace_path = workspace_path

    def to_dict(self) -> Dict[str, Any]:
        """설정을 딕셔너리로 변환."""
        return {
            "enable_planning": self.enable_planning,
            "enable_filesystem": self.enable_filesystem,
            "enable_summarization": self.enable_summarization,
            "interrupt_on": self.interrupt_on,
            "auto_approve_safe": self.auto_approve_safe,
            "summarization_threshold": self.summarization_threshold,
            "workspace_path": self.workspace_path,
        }
