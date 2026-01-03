"""SQL Expert SubAgent for Deep Agent V3.

SQL 생성 및 실행을 전담하는 SubAgent.
기존 react/tools/sql_query.py를 기반으로 SubAgent 패턴으로 재구성.

주요 기능:
- 자연어 질문을 SQL로 변환
- 도메인 컨텍스트 활용
- SQL Dialect 지원 (PostgreSQL, Trino 등)
- interrupt_on 지원으로 실행 전 승인 가능
"""

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional

import nest_asyncio
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from . import SubagentDefinition, SubagentResult, SQL_EXPERT_SYSTEM_PROMPT

# Enable nested event loops for sync wrapper
nest_asyncio.apply()

logger = logging.getLogger(__name__)


# =============================================================================
# Input/Output Schemas
# =============================================================================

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


# =============================================================================
# SQL Query Tool (for SubAgent)
# =============================================================================

class SQLQueryTool:
    """SQL 쿼리 생성 및 실행 도구.

    기존 LangGraph SQL 파이프라인을 래핑:
    1. 스키마 검색 (tri-hybrid)
    2. Few-shot 예시 검색
    3. LLM으로 SQL 생성
    4. SQL 실행
    5. 결과 평가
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

    주의:
    - domain_context를 전달하면 더 정확한 SQL이 생성됩니다
    - rpt_ 테이블은 JOIN 없이 단독 사용하세요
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
        logger.info(f"[SQLExpert] Processing: {question[:100]}")
        start_time = time.time()

        try:
            # Import the existing LangGraph pipeline
            from app.agents.graph import run_sql_agent

            # Call existing pipeline with domain context override
            result = await run_sql_agent(
                user_query=question,
                session_id=None,
                llm_model=None,
                target_id=self.target_id,
                domain_context_override=domain_context
            )

            # Extract and format results
            query_result = result.get("result", {})
            execution_time_ms = int((time.time() - start_time) * 1000)

            output = {
                "sql": result.get("sql", ""),
                "explanation": result.get("response", ""),
                "data": query_result.get("data", []) if isinstance(query_result, dict) else [],
                "columns": self._extract_columns(result),
                "row_count": query_result.get("row_count", 0) if isinstance(query_result, dict) else 0,
                "success": result.get("success", False),
                "error": None,
                "llm_score": result.get("evaluation", {}).get("score", 0.0),
                "execution_time_ms": execution_time_ms
            }

            if output["success"]:
                logger.info(
                    f"[SQLExpert] Success: {output['row_count']} rows, "
                    f"{output['execution_time_ms']}ms"
                )
            else:
                logger.warning(f"[SQLExpert] Failed")

            return output

        except Exception as e:
            logger.error(f"[SQLExpert] Error: {e}", exc_info=True)
            return {
                "sql": "",
                "explanation": "",
                "data": [],
                "columns": [],
                "row_count": 0,
                "success": False,
                "error": str(e),
                "llm_score": 0.0,
                "execution_time_ms": int((time.time() - start_time) * 1000)
            }

    def _extract_columns(self, result: Dict[str, Any]) -> List[str]:
        """Extract column names from result."""
        query_result = result.get("result", {})
        if not isinstance(query_result, dict):
            return []

        columns = query_result.get("columns", [])

        if columns and isinstance(columns[0], dict):
            return [c.get("name", "") for c in columns]
        elif columns and isinstance(columns[0], str):
            return columns
        elif query_result.get("data"):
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
        """Synchronous wrapper for execute."""
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(
            self.execute(question, domain_context)
        )


# =============================================================================
# SQL Expert SubAgent Factory
# =============================================================================

def get_dialect_info(datasource_type: str = "postgresql") -> Dict[str, str]:
    """Get SQL dialect information.

    Args:
        datasource_type: Database type (postgresql, trino, etc.)

    Returns:
        Dict with dialect_name and dialect_features
    """
    dialects = {
        "postgresql": {
            "name": "PostgreSQL",
            "features": """
- 문자열: 작은따옴표 사용 ('value')
- 날짜 함수: DATE_TRUNC(), EXTRACT(), TO_CHAR()
- 집계: COUNT(), SUM(), AVG(), MIN(), MAX()
- 윈도우 함수: ROW_NUMBER(), LAG(), LEAD()
- NULL 처리: COALESCE(), NULLIF()
"""
        },
        "trino": {
            "name": "Trino (PrestoSQL)",
            "features": """
- 문자열: 작은따옴표 사용 ('value')
- 날짜 함수: date_trunc(), date_add(), date_diff()
- 집계: count(), sum(), avg(), min(), max()
- 배열: ARRAY[], array_agg(), UNNEST()
- 맵: MAP{}, map_keys(), map_values()
- LIMIT 절 지원
"""
        },
        "default": {
            "name": "SQL Standard",
            "features": """
- 표준 SQL 문법 사용
- 데이터베이스 특화 함수 사용 자제
"""
        }
    }
    return dialects.get(datasource_type, dialects["default"])


def create_sql_expert_subagent(
    target_id: Optional[str] = None,
    datasource_type: str = "postgresql",
    requires_approval: bool = True
) -> SubagentDefinition:
    """Create SQL Expert SubAgent.

    Args:
        target_id: Target database identifier
        datasource_type: Database type for dialect info
        requires_approval: Whether SQL execution requires approval

    Returns:
        SubagentDefinition for SQL Expert
    """
    # Get dialect info
    dialect = get_dialect_info(datasource_type)

    # Create system prompt with dialect info
    system_prompt = SQL_EXPERT_SYSTEM_PROMPT.format(
        dialect_name=dialect["name"],
        dialect_features=dialect["features"]
    )

    # Create tool
    sql_tool = SQLQueryTool(target_id=target_id)

    return SubagentDefinition(
        name="sql-expert",
        description="SQL 생성 및 실행 전문가. 자연어 질문을 정확한 SQL로 변환합니다.",
        system_prompt=system_prompt,
        tools=[sql_tool.as_langchain_tool()],
        enabled=True,
        requires_approval=requires_approval,
        config={
            "target_id": target_id,
            "datasource_type": datasource_type,
            "max_retry": 2,
            "timeout_seconds": 60
        }
    )


# =============================================================================
# SubAgent Execution
# =============================================================================

async def run_sql_expert(
    question: str,
    domain_context: Optional[str] = None,
    target_id: Optional[str] = None
) -> SubagentResult:
    """Run SQL Expert SubAgent.

    Args:
        question: Natural language question
        domain_context: Domain context from search_glossary
        target_id: Target database identifier

    Returns:
        SubagentResult with execution results
    """
    start_time = time.time()
    tool = SQLQueryTool(target_id=target_id)

    try:
        result = await tool.execute(question, domain_context)
        execution_time_ms = int((time.time() - start_time) * 1000)

        return SubagentResult(
            subagent_name="sql-expert",
            success=result.get("success", False),
            result=result,
            error=result.get("error"),
            execution_time_ms=execution_time_ms,
            tool_calls=["sql_query"]
        )

    except Exception as e:
        logger.error(f"[SQLExpert] SubAgent error: {e}", exc_info=True)
        return SubagentResult(
            subagent_name="sql-expert",
            success=False,
            result={},
            error=str(e),
            execution_time_ms=int((time.time() - start_time) * 1000),
            tool_calls=["sql_query"]
        )


# Export
__all__ = [
    "SQLQueryTool",
    "SQLQueryInput",
    "SQLQueryOutput",
    "create_sql_expert_subagent",
    "run_sql_expert",
    "get_dialect_info",
]
