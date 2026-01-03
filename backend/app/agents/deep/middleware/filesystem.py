"""
Filesystem Middleware.
======================

쿼리 결과를 파일로 내보내는 기능을 제공하는 Middleware입니다.

기능:
- export_result: 쿼리 결과를 CSV/Excel/JSON으로 내보내기
- list_exports: 내보낸 파일 목록 조회
- 자동 상태 동기화

Usage:
    >>> middleware = FilesystemMiddleware(workspace_path="/exports")
    >>> tools = middleware.tools  # [export_result, list_exports]
"""

from typing import Any, Dict, List, Optional, Tuple

from langchain_core.tools import BaseTool

from app.agents.deep.middleware.base import BaseMiddleware
from app.agents.deep.tools.filesystem_tools import (
    create_filesystem_tools,
    get_filesystem_state,
    sync_query_result,
    sync_exports_with_state,
)


class FilesystemMiddleware(BaseMiddleware):
    """
    Filesystem Middleware.

    에이전트에게 파일 내보내기 기능을 제공합니다.
    쿼리 결과를 다양한 형식으로 저장할 수 있습니다.

    Attributes:
        workspace_path: 파일 저장 경로
        auto_sync: 상태 자동 동기화 여부
    """

    def __init__(
        self,
        workspace_path: str = "/exports",
        auto_sync: bool = True,
    ):
        """
        FilesystemMiddleware 초기화.

        Args:
            workspace_path: 파일 저장 경로 (기본: /exports)
            auto_sync: 쿼리 결과 자동 동기화 (기본: True)
        """
        self.workspace_path = workspace_path
        self.auto_sync = auto_sync
        self._tools = create_filesystem_tools()

        # Filesystem 상태 초기화
        fs_state = get_filesystem_state(workspace_path)
        fs_state.workspace_path = workspace_path

    @property
    def name(self) -> str:
        """Middleware 이름."""
        return "filesystem"

    @property
    def tools(self) -> List[BaseTool]:
        """제공하는 도구 목록."""
        return self._tools

    @property
    def system_prompt_addition(self) -> str:
        """시스템 프롬프트 추가."""
        return f"""
## File Export
You can export query results to files:

1. **export_result**: Export query results to a file
   - Formats: CSV, Excel (xlsx), JSON
   - Specify filename and format
   - Add description for later reference

2. **list_exports**: List all exported files
   - View all exports or filter by format

Files are saved to: {self.workspace_path}

Example workflow:
1. Execute query to get results
2. Use export_result to save important data
3. Use list_exports to confirm the export
"""

    @property
    def state_schema_additions(self) -> Dict[str, Any]:
        """상태 스키마 추가."""
        return {
            "exported_files": [],
            "workspace_path": self.workspace_path,
        }

    async def before_agent(
        self,
        state: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """
        에이전트 실행 전 Filesystem 상태 초기화.
        """
        return {
            "workspace_path": self.workspace_path,
        }

    async def wrap_tool_call(
        self,
        state: Dict[str, Any],
        tool_name: str,
        tool_input: Any,
        tool_output: Any,
    ) -> Tuple[Any, Optional[Dict[str, Any]]]:
        """
        도구 호출 후 상태 동기화.

        query_execute 후 쿼리 결과를 Filesystem 상태에 동기화합니다.
        export_result 후 내보내기 목록을 에이전트 상태에 동기화합니다.
        """
        # query_execute 완료 시 쿼리 결과 동기화
        if self.auto_sync and tool_name == "query_execute":
            sync_query_result(state)

        # export_result 완료 시 상태 동기화
        if tool_name == "export_result":
            fs_state = get_filesystem_state()
            state_update = {
                "exported_files": [f.to_dict() for f in fs_state.exported_files],
            }
            return tool_output, state_update

        return tool_output, None


# 싱글톤 인스턴스
_filesystem_middleware: Optional[FilesystemMiddleware] = None


def get_filesystem_middleware(
    workspace_path: str = "/exports",
    auto_sync: bool = True,
) -> FilesystemMiddleware:
    """
    Filesystem Middleware 인스턴스를 반환합니다.
    """
    global _filesystem_middleware
    if _filesystem_middleware is None:
        _filesystem_middleware = FilesystemMiddleware(
            workspace_path=workspace_path,
            auto_sync=auto_sync,
        )
    return _filesystem_middleware
