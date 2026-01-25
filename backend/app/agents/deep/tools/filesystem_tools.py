"""
Filesystem Tools for Deep Agent.
================================

쿼리 결과를 파일로 내보내는 도구입니다.

도구:
- export_result: 쿼리 결과를 CSV/Excel/JSON으로 내보내기
- list_exports: 내보낸 파일 목록 조회

Usage:
    # 에이전트가 직접 호출
    await export_result.ainvoke({
        "filename": "monthly_sales.csv",
        "format": "csv",
    })
"""

import csv
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO, StringIO
from typing import Any, Dict, List, Optional

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field


@dataclass
class ExportedFile:
    """내보낸 파일 정보."""
    filename: str
    path: str
    format: str
    size_bytes: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)
    row_count: int = 0
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "filename": self.filename,
            "path": self.path,
            "format": self.format,
            "size_bytes": self.size_bytes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "row_count": self.row_count,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ExportedFile":
        return cls(
            filename=data["filename"],
            path=data["path"],
            format=data["format"],
            size_bytes=data.get("size_bytes", 0),
            created_at=datetime.fromisoformat(data["created_at"]) if data.get("created_at") else datetime.utcnow(),
            row_count=data.get("row_count", 0),
            description=data.get("description", ""),
        )

logger = logging.getLogger(__name__)


class ExportResultInput(BaseModel):
    """export_result 도구 입력 스키마."""

    filename: str = Field(
        description="내보낼 파일명. 확장자는 자동으로 추가됩니다. "
        "예: 'monthly_sales' → 'monthly_sales.csv'"
    )
    format: str = Field(
        default="csv",
        description="파일 형식. 'csv', 'xlsx', 'json' 중 하나.",
    )
    description: str = Field(
        default="",
        description="파일 설명. 나중에 파일을 찾을 때 유용합니다.",
    )


class ListExportsInput(BaseModel):
    """list_exports 도구 입력 스키마."""

    format_filter: Optional[str] = Field(
        default=None,
        description="필터링할 형식. 'csv', 'xlsx', 'json' 중 하나. None이면 전체 조회.",
    )


class FilesystemToolsState:
    """
    Filesystem 도구들이 공유하는 상태.

    싱글톤 패턴으로 에이전트 실행 중 상태를 유지합니다.
    """

    def __init__(self, workspace_path: str = "/exports"):
        self.workspace_path = workspace_path
        self.exported_files: List[ExportedFile] = []
        self._query_result: Dict[str, Any] = {}

    def set_query_result(self, result: Dict[str, Any]):
        """현재 쿼리 결과를 설정합니다."""
        self._query_result = result

    def get_query_result(self) -> Dict[str, Any]:
        """현재 쿼리 결과를 반환합니다."""
        return self._query_result

    def add_export(self, export: ExportedFile):
        """내보낸 파일을 목록에 추가합니다."""
        self.exported_files.append(export)

    def reset(self):
        """상태 초기화."""
        self.exported_files = []
        self._query_result = {}

    def to_state_dict(self) -> Dict[str, Any]:
        """상태를 딕셔너리로 변환."""
        return {
            "exported_files": [f.to_dict() for f in self.exported_files],
            "workspace_path": self.workspace_path,
        }

    def from_state_dict(self, state: Dict[str, Any]):
        """딕셔너리에서 상태 복원."""
        self.exported_files = [
            ExportedFile.from_dict(f) for f in state.get("exported_files", [])
        ]
        self.workspace_path = state.get("workspace_path", "/exports")


# 싱글톤 인스턴스
_filesystem_state: Optional[FilesystemToolsState] = None


def get_filesystem_state(workspace_path: str = "/exports") -> FilesystemToolsState:
    """Filesystem 상태 싱글톤 인스턴스를 반환합니다."""
    global _filesystem_state
    if _filesystem_state is None:
        _filesystem_state = FilesystemToolsState(workspace_path)
    return _filesystem_state


def _export_to_csv(data: List[Dict[str, Any]], columns: List[str]) -> str:
    """데이터를 CSV 문자열로 변환합니다."""
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for row in data:
        writer.writerow({col: row.get(col, "") for col in columns})
    return output.getvalue()


def _export_to_json(data: List[Dict[str, Any]]) -> str:
    """데이터를 JSON 문자열로 변환합니다."""
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def _export_to_xlsx(data: List[Dict[str, Any]], columns: List[str]) -> bytes:
    """데이터를 Excel 바이트로 변환합니다."""
    try:
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active

        # 헤더 작성
        for col_idx, col_name in enumerate(columns, 1):
            ws.cell(row=1, column=col_idx, value=col_name)

        # 데이터 작성
        for row_idx, row_data in enumerate(data, 2):
            for col_idx, col_name in enumerate(columns, 1):
                ws.cell(row=row_idx, column=col_idx, value=row_data.get(col_name, ""))

        # 바이트로 저장
        output = BytesIO()
        wb.save(output)
        return output.getvalue()

    except ImportError:
        logger.warning("openpyxl not installed, falling back to CSV")
        raise ValueError("Excel export requires openpyxl. Please install it or use CSV format.")


def _export_result(filename: str, format: str = "csv", description: str = "") -> str:
    """
    쿼리 결과를 파일로 내보냅니다.

    Args:
        filename: 파일명 (확장자 없이)
        format: 파일 형식 (csv, xlsx, json)
        description: 파일 설명

    Returns:
        내보내기 결과 메시지
    """
    state = get_filesystem_state()
    query_result = state.get_query_result()

    if not query_result:
        return "내보낼 쿼리 결과가 없습니다. 먼저 쿼리를 실행하세요."

    data = query_result.get("data", [])
    columns_info = query_result.get("columns", [])
    columns = [col.get("name", f"col_{i}") for i, col in enumerate(columns_info)]

    if not data:
        return "쿼리 결과가 비어 있습니다."

    # 형식 검증
    format = format.lower()
    if format not in ["csv", "xlsx", "json"]:
        return f"지원하지 않는 형식입니다: {format}. 'csv', 'xlsx', 'json' 중 하나를 사용하세요."

    # 파일명 정리
    filename = filename.strip()
    if filename.endswith(f".{format}"):
        filename = filename[: -(len(format) + 1)]

    full_filename = f"{filename}.{format}"
    file_path = os.path.join(state.workspace_path, full_filename)

    try:
        # 디렉토리 생성
        os.makedirs(state.workspace_path, exist_ok=True)

        # 형식별 내보내기
        if format == "csv":
            content = _export_to_csv(data, columns)
            with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(content)
            size_bytes = len(content.encode("utf-8-sig"))

        elif format == "json":
            content = _export_to_json(data)
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
            size_bytes = len(content.encode("utf-8"))

        elif format == "xlsx":
            content_bytes = _export_to_xlsx(data, columns)
            with open(file_path, "wb") as f:
                f.write(content_bytes)
            size_bytes = len(content_bytes)

        # 내보내기 기록
        export = ExportedFile(
            filename=full_filename,
            path=file_path,
            format=format,
            size_bytes=size_bytes,
            created_at=datetime.utcnow(),
            row_count=len(data),
            description=description,
        )
        state.add_export(export)

        return f"""파일이 성공적으로 내보내졌습니다.

파일명: {full_filename}
경로: {file_path}
형식: {format.upper()}
행 수: {len(data):,}
크기: {size_bytes:,} bytes
{f'설명: {description}' if description else ''}

'list_exports' 도구로 내보낸 파일 목록을 확인할 수 있습니다."""

    except Exception as e:
        logger.error(f"Export failed: {e}")
        return f"파일 내보내기 실패: {str(e)}"


def _list_exports(format_filter: Optional[str] = None) -> str:
    """
    내보낸 파일 목록을 조회합니다.

    Args:
        format_filter: 필터링할 형식

    Returns:
        파일 목록 문자열
    """
    state = get_filesystem_state()

    if not state.exported_files:
        return "내보낸 파일이 없습니다."

    # 필터링
    files = state.exported_files
    if format_filter:
        format_filter = format_filter.lower()
        files = [f for f in files if f.format == format_filter]

        if not files:
            return f"'{format_filter}' 형식의 파일이 없습니다."

    # 목록 포맷
    lines = []
    for f in files:
        created = f.created_at.strftime("%Y-%m-%d %H:%M") if f.created_at else "unknown"
        lines.append(
            f"  [{f.format.upper()}] {f.filename}\n"
            f"       경로: {f.path}\n"
            f"       행 수: {f.row_count:,}, 크기: {f.size_bytes:,} bytes\n"
            f"       생성: {created}"
            + (f"\n       설명: {f.description}" if f.description else "")
        )

    return f"""내보낸 파일 목록 ({len(files)}개):

{chr(10).join(lines)}"""


# 도구 인스턴스 생성
export_result_tool = StructuredTool.from_function(
    func=_export_result,
    name="export_result",
    description="현재 쿼리 결과를 파일로 내보냅니다. CSV, Excel(xlsx), JSON 형식을 지원합니다. "
    "파일은 workspace 디렉토리에 저장됩니다.",
    args_schema=ExportResultInput,
    return_direct=False,
)

list_exports_tool = StructuredTool.from_function(
    func=_list_exports,
    name="list_exports",
    description="내보낸 파일 목록을 조회합니다. 특정 형식만 보려면 format_filter를 사용하세요.",
    args_schema=ListExportsInput,
    return_direct=False,
)


def create_filesystem_tools() -> List[BaseTool]:
    """
    Filesystem 관련 도구 목록을 반환합니다.

    Returns:
        [export_result, list_exports] 도구 리스트
    """
    return [export_result_tool, list_exports_tool]


def sync_query_result(state: Dict[str, Any]):
    """
    에이전트 상태에서 쿼리 결과를 Filesystem 상태로 동기화합니다.

    Args:
        state: 에이전트 상태
    """
    fs_state = get_filesystem_state()
    query_result = state.get("query_result", {})
    if query_result:
        fs_state.set_query_result(query_result)


def sync_exports_with_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Filesystem 상태를 에이전트 상태로 동기화합니다.

    Args:
        state: 에이전트 상태

    Returns:
        업데이트된 상태
    """
    fs_state = get_filesystem_state()
    return {
        **state,
        "exported_files": [f.to_dict() for f in fs_state.exported_files],
    }
