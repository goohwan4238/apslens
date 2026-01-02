"""SQL Query Tool for ReAct Agent.

This tool wraps the existing LangGraph SQL pipeline as a single tool,
handling schema search, SQL generation, and execution.
"""

import asyncio
import logging
from typing import Any, Dict, List, Optional

import nest_asyncio
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

# Enable nested event loops for sync wrapper
nest_asyncio.apply()

logger = logging.getLogger(__name__)


class SQLQueryInput(BaseModel):
    """Input schema for sql_query tool."""
    question: str = Field(
        description="SQL로 변환할 자연어 질문"
    )
    domain_context: Optional[str] = Field(
        default=None,
        description="search_glossary에서 얻은 도메인 컨텍스트"
    )


class SQLQueryOutput(BaseModel):
    """Output schema for sql_query tool."""
    sql: str = Field(default="", description="생성된 SQL 쿼리")
    explanation: str = Field(default="", description="SQL 설명")
    data: List[Dict[str, Any]] = Field(default_factory=list, description="쿼리 결과 데이터")
    columns: List[str] = Field(default_factory=list, description="결과 컬럼 목록")
    row_count: int = Field(default=0, description="결과 행 수")
    success: bool = Field(default=False, description="실행 성공 여부")
    error: Optional[str] = Field(default=None, description="에러 메시지")
    llm_score: float = Field(default=0.0, description="LLM 평가 점수")
    execution_time_ms: int = Field(default=0, description="실행 시간 (ms)")


class SQLQueryTool:
    """Tool for generating and executing SQL queries.

    This tool wraps the existing LangGraph SQL pipeline:
    1. Schema search (tri-hybrid: glossary + keyword + vector)
    2. Few-shot example retrieval
    3. SQL generation via LLM
    4. SQL execution
    5. Result evaluation

    The tool should be used AFTER search_glossary to include
    domain context for better SQL generation.
    """

    name = "sql_query"
    description = """자연어 질문을 SQL로 변환하고 데이터베이스에서 실행합니다.

    사용 시점:
    - search_glossary로 도메인 컨텍스트를 얻은 후 사용
    - 데이터베이스에서 데이터를 조회할 때

    입력:
    - question: SQL로 변환할 자연어 질문
    - domain_context: search_glossary에서 얻은 도메인 컨텍스트 (중요!)

    출력:
    - sql: 생성된 SQL 쿼리
    - data: 쿼리 실행 결과 데이터
    - columns: 결과 컬럼 목록
    - row_count: 결과 행 수
    - success: 실행 성공 여부
    - error: 에러 메시지 (실패 시)

    내부 동작:
    1. 관련 테이블 스키마 검색 (tri-hybrid)
    2. 유사 쿼리 예시 검색 (few-shot)
    3. LLM으로 SQL 생성
    4. SQL 실행 및 결과 반환
    5. 결과 품질 평가

    주의:
    - domain_context를 전달하면 더 정확한 SQL이 생성됩니다
    - rpt_ 테이블은 JOIN 없이 단독 사용하세요
    - 실패 시 error 필드에서 원인을 확인하세요
    """

    def __init__(self, target_id: Optional[str] = None):
        """Initialize tool.

        Args:
            target_id: Target database identifier
        """
        self.target_id = target_id

    async def execute(
        self,
        question: str,
        domain_context: Optional[str] = None
    ) -> Dict[str, Any]:
        """Execute SQL query pipeline.

        Args:
            question: Natural language question to convert to SQL
            domain_context: Domain context from search_glossary

        Returns:
            Dict with sql, data, columns, success, error, etc.
        """
        logger.info(f"[SQLQuery] Processing: {question[:100]}")

        try:
            # Import the existing LangGraph pipeline
            from app.agents.graph import run_sql_agent

            # Call existing pipeline with domain context override
            result = await run_sql_agent(
                user_query=question,
                session_id=None,  # ReAct manages its own session
                llm_model=None,
                target_id=self.target_id,
                domain_context_override=domain_context
            )

            # Extract and format results
            # run_sql_agent returns: {response, sql, result, visualization, evaluation, success, ...}
            query_result = result.get("result", {})
            output = {
                "sql": result.get("sql", ""),
                "explanation": result.get("response", ""),
                "data": query_result.get("data", []) if isinstance(query_result, dict) else [],
                "columns": self._extract_columns(result),
                "row_count": query_result.get("row_count", 0) if isinstance(query_result, dict) else 0,
                "success": result.get("success", False),
                "error": None,  # run_sql_agent doesn't return error_message directly
                "llm_score": result.get("evaluation", {}).get("score", 0.0),
                "execution_time_ms": result.get("execution_time_ms", 0)
            }

            if output["success"]:
                logger.info(
                    f"[SQLQuery] Success: {output['row_count']} rows, "
                    f"{output['execution_time_ms']}ms"
                )
            else:
                logger.warning(f"[SQLQuery] Failed: {output['error']}")

            return output

        except Exception as e:
            logger.error(f"[SQLQuery] Error: {e}", exc_info=True)
            return {
                "sql": "",
                "explanation": "",
                "data": [],
                "columns": [],
                "row_count": 0,
                "success": False,
                "error": str(e),
                "llm_score": 0.0,
                "execution_time_ms": 0
            }

    def _extract_columns(self, result: Dict[str, Any]) -> List[str]:
        """Extract column names from result.

        run_sql_agent returns: {result: {data: [...], columns: [...], row_count: N}}
        """
        query_result = result.get("result", {})
        if not isinstance(query_result, dict):
            return []

        columns = query_result.get("columns", [])

        if columns and isinstance(columns[0], dict):
            # Format: [{"name": "col1", "type": "varchar"}, ...]
            return [c.get("name", "") for c in columns]
        elif columns and isinstance(columns[0], str):
            # Format: ["col1", "col2", ...]
            return columns
        elif query_result.get("data"):
            # Extract from first row
            first_row = query_result["data"][0]
            if isinstance(first_row, dict):
                return list(first_row.keys())

        return []

    def as_langchain_tool(self) -> StructuredTool:
        """Convert to LangChain StructuredTool."""
        return StructuredTool.from_function(
            name=self.name,
            description=self.description,
            func=self._sync_execute,
            coroutine=self.execute,
            args_schema=SQLQueryInput
        )

    def _sync_execute(
        self,
        question: str,
        domain_context: Optional[str] = None
    ) -> Dict[str, Any]:
        """Synchronous wrapper for execute (required by LangChain).

        Uses nest_asyncio to handle nested event loops properly.
        """
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(
            self.execute(question, domain_context)
        )
