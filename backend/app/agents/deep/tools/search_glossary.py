"""Search Glossary Tool for Deep Agent V3.

도메인 용어집 검색 도구.
기존 react/tools/search_glossary.py를 기반으로 Deep Agent용으로 복제.

이 도구는 Main Agent에서 직접 사용됩니다 (SubAgent 아님).

주요 기능:
- 도메인 용어집에서 비즈니스 용어 검색
- 관련 테이블 및 컬럼 정보 획득
- Hybrid 검색 (키워드 + 벡터)
- SQL 생성을 위한 도메인 컨텍스트 구성
"""

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional

import nest_asyncio
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

# Enable nested event loops for sync wrapper
nest_asyncio.apply()

logger = logging.getLogger(__name__)


# =============================================================================
# Input/Output Schemas
# =============================================================================

class SearchGlossaryInput(BaseModel):
    """Input schema for search_glossary tool."""

    query: str = Field(
        description="검색할 도메인 용어 또는 사용자 질문"
    )
    limit: int = Field(
        default=10,
        description="반환할 최대 용어 수"
    )


class SearchGlossaryOutput(BaseModel):
    """Output schema for search_glossary tool."""

    matched_terms: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="매칭된 용어집 항목들"
    )
    related_tables: List[str] = Field(
        default_factory=list,
        description="관련 테이블 목록"
    )
    domain_context: str = Field(
        default="",
        description="SQL 생성에 사용할 도메인 컨텍스트"
    )
    hybrid_results: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Hybrid 검색 결과 (테이블 정보)"
    )


# =============================================================================
# Search Glossary Tool
# =============================================================================

class SearchGlossaryTool:
    """도메인 용어집 검색 도구.

    SQL 생성 전 도메인 용어를 이해하기 위해 사용:
    1. 도메인 용어 정의 검색 (RTF, PSI, OEE 등)
    2. 관련 테이블 찾기
    3. SQL 생성을 위한 컨텍스트 구성
    """

    name = "search_glossary"
    description = """도메인 용어집에서 비즈니스 용어를 검색하고 관련 테이블을 찾습니다.

    사용 시점:
    - SQL 생성 전에 반드시 사용하여 도메인 용어 이해
    - RTF, PSI, OEE, BOH 등 약어의 의미 확인
    - 관련 테이블과 컬럼 정보 획득

    입력:
    - query: 검색할 용어 또는 질문 (예: "RTF 90% 제품")
    - limit: 반환할 최대 용어 수 (기본값: 10)

    출력:
    - matched_terms: 매칭된 용어집 항목 (용어, 정의, 수식, 관련 테이블)
    - related_tables: 관련 테이블 목록
    - domain_context: sql_query에 전달할 도메인 컨텍스트
    - hybrid_results: 키워드+벡터 검색으로 찾은 테이블 정보

    주의: sql-expert 호출 시 domain_context를 반드시 전달하세요!
    """

    def __init__(self, target_id: Optional[str] = None):
        """Initialize tool.

        Args:
            target_id: Target database identifier
        """
        self.target_id = target_id
        self._domain_service = None
        self._keyword_service = None

    @property
    def domain_service(self):
        """Lazy load domain knowledge service."""
        if self._domain_service is None:
            from app.services.domain_knowledge_service import DomainKnowledgeService
            self._domain_service = DomainKnowledgeService(target_id=self.target_id)
        return self._domain_service

    @property
    def keyword_service(self):
        """Lazy load keyword mapping service."""
        if self._keyword_service is None:
            from app.services.keyword_mapping_service import KeywordMappingService
            self._keyword_service = KeywordMappingService(target_id=self.target_id)
        return self._keyword_service

    async def execute(
        self,
        query: str,
        limit: int = 10
    ) -> Dict[str, Any]:
        """Execute glossary search.

        Args:
            query: Search query (user question or term)
            limit: Maximum number of terms to return

        Returns:
            Dict with matched_terms, related_tables, domain_context
        """
        logger.info(f"[SearchGlossary] Searching for: {query[:100]}")
        start_time = time.time()

        try:
            # 1. Search glossary
            glossary_matches = []
            try:
                glossary_matches = await self.domain_service.search_glossary(
                    query=query,
                    limit=limit
                )
            except Exception as glossary_error:
                logger.warning(f"Glossary search failed (continuing without): {glossary_error}")

            # 2. Extract related tables from glossary
            related_tables = set()
            matched_terms = []

            for entry in glossary_matches:
                term_dict = {
                    "term": entry.term,
                    "definition": entry.definition,
                    "category": entry.category,
                    "formula": entry.formula,
                    "usage_guide": getattr(entry, 'usage_guide', None),
                    "related_tables": entry.related_tables or [],
                    "related_columns": entry.related_columns or [],
                    "keywords": entry.keywords or []
                }
                matched_terms.append(term_dict)

                if entry.related_tables:
                    related_tables.update(entry.related_tables)

            # 3. Search column value codes by display_name (Korean → English mapping)
            # 예: "전자제품" 검색 → products.category = 'Electronics' 매핑 발견
            matched_column_codes = []
            try:
                column_code_matches = await self.domain_service.search_column_codes_by_display_name(
                    query=query,
                    limit=10
                )
                for code in column_code_matches:
                    related_tables.add(code.table_name)
                    matched_column_codes.append({
                        "table_name": code.table_name,
                        "column_name": code.column_name,
                        "code_value": code.code_value,
                        "display_name": code.display_name,
                    })
                    logger.info(
                        f"[SearchGlossary] Found column code mapping: "
                        f"{code.display_name} → {code.table_name}.{code.column_name} = '{code.code_value}'"
                    )
            except Exception as e:
                logger.warning(f"Column code search failed: {e}")

            # 4. Hybrid search for additional tables
            hybrid_results = []
            try:
                search_results = await self.keyword_service.hybrid_search(
                    query=query,
                    glossary_weight=0.4,
                    keyword_weight=0.3,
                    vector_weight=0.3,
                    top_k=5
                )
                for result in search_results:
                    table_name = result.table_name
                    related_tables.add(table_name)
                    if result.is_glossary_match:
                        match_type = "glossary"
                    elif result.keyword_score > result.vector_score:
                        match_type = "keyword"
                    else:
                        match_type = "vector"
                    hybrid_results.append({
                        "table_name": table_name,
                        "score": result.combined_score,
                        "match_type": match_type
                    })
            except Exception as e:
                logger.warning(f"Hybrid search failed: {e}")

            # 4. Build domain context
            domain_context = await self._build_domain_context(
                query=query,
                matched_terms=matched_terms,
                related_tables=list(related_tables)
            )

            execution_time_ms = int((time.time() - start_time) * 1000)

            result = {
                "matched_terms": matched_terms,
                "related_tables": list(related_tables),
                "domain_context": domain_context,
                "hybrid_results": hybrid_results,
                "execution_time_ms": execution_time_ms
            }

            logger.info(
                f"[SearchGlossary] Found {len(matched_terms)} terms, "
                f"{len(related_tables)} tables in {execution_time_ms}ms"
            )

            return result

        except Exception as e:
            logger.error(f"[SearchGlossary] Error: {e}", exc_info=True)
            return {
                "matched_terms": [],
                "related_tables": [],
                "domain_context": "",
                "hybrid_results": [],
                "error": str(e)
            }

    async def _build_domain_context(
        self,
        query: str,
        matched_terms: List[Dict],
        related_tables: List[str]
    ) -> str:
        """Build domain context string for SQL generation.

        Includes:
        - Matched glossary terms with definitions
        - Column value codes (Korean ↔ English mappings)
        - Related tables
        """
        context_parts = []

        if matched_terms:
            context_parts.append("## 도메인 용어 정보")
            for term in matched_terms[:5]:
                context_parts.append(f"\n### {term['term']}")
                context_parts.append(f"- 정의: {term['definition']}")
                if term.get('formula'):
                    context_parts.append(f"- 수식: {term['formula']}")
                if term.get('usage_guide'):
                    context_parts.append(f"- **[중요] 사용 규칙**: {term['usage_guide']}")
                if term.get('related_tables'):
                    context_parts.append(f"- 관련 테이블: {', '.join(term['related_tables'])}")
                if term.get('related_columns'):
                    context_parts.append(f"- 관련 컬럼: {', '.join(term['related_columns'])}")

        # Add column value codes for related tables (Korean ↔ English mappings)
        if related_tables:
            try:
                column_codes = await self.domain_service.get_column_codes_for_tables(related_tables)
                if column_codes:
                    context_parts.append("\n## 컬럼 값 코드 (한국어 ↔ 영어 매핑)")
                    context_parts.append("**중요**: SQL WHERE 조건에서 반드시 code_value(영문)를 사용하세요!")
                    for table_name, columns in column_codes.items():
                        for column_name, codes in columns.items():
                            context_parts.append(f"\n### {table_name}.{column_name}")
                            for code in codes:
                                code_line = f"- `'{code.code_value}'`"
                                if code.display_name:
                                    code_line += f" = {code.display_name}"
                                if code.description:
                                    code_line += f" ({code.description})"
                                context_parts.append(code_line)
            except Exception as e:
                logger.warning(f"Failed to get column codes: {e}")

        if related_tables:
            context_parts.append(f"\n## 관련 테이블")
            context_parts.append(f"- {', '.join(related_tables)}")

        return "\n".join(context_parts)

    def as_langchain_tool(self) -> StructuredTool:
        """Convert to LangChain StructuredTool."""
        return StructuredTool.from_function(
            name=self.name,
            description=self.description,
            func=self._sync_execute,
            coroutine=self.execute,
            args_schema=SearchGlossaryInput
        )

    def _sync_execute(self, query: str, limit: int = 10) -> Dict[str, Any]:
        """Synchronous wrapper for execute."""
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(
            self.execute(query, limit)
        )


# =============================================================================
# Factory Function
# =============================================================================

def create_search_glossary_tool(target_id: Optional[str] = None) -> StructuredTool:
    """Create Search Glossary tool for Deep Agent.

    Args:
        target_id: Target database identifier

    Returns:
        LangChain StructuredTool
    """
    tool = SearchGlossaryTool(target_id=target_id)
    return tool.as_langchain_tool()


# Export
__all__ = [
    "SearchGlossaryTool",
    "SearchGlossaryInput",
    "SearchGlossaryOutput",
    "create_search_glossary_tool",
]
