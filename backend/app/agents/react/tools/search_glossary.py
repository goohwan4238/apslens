"""Search Glossary Tool for ReAct Agent.

This tool searches domain glossary and keyword mappings to find
relevant business terms and related database tables.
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


class SearchGlossaryTool:
    """Tool for searching domain glossary and related tables.

    This tool should be used FIRST before sql_query to:
    1. Understand domain-specific terminology (RTF, PSI, OEE, etc.)
    2. Find related database tables
    3. Build domain context for SQL generation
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

    주의: sql_query 호출 시 domain_context를 반드시 전달하세요!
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

        try:
            # 1. Search glossary (with error handling for DB schema issues)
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

            # 3. Hybrid search for additional tables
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
                    # Determine match type based on highest scoring source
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

            result = {
                "matched_terms": matched_terms,
                "related_tables": list(related_tables),
                "domain_context": domain_context,
                "hybrid_results": hybrid_results
            }

            logger.info(
                f"[SearchGlossary] Found {len(matched_terms)} terms, "
                f"{len(related_tables)} tables"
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
        """Build domain context string for SQL generation."""
        context_parts = []

        if matched_terms:
            context_parts.append("## 도메인 용어 정보")
            for term in matched_terms[:5]:  # Limit to 5 terms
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
        """Synchronous wrapper for execute (required by LangChain).

        Uses nest_asyncio to handle nested event loops properly.
        """
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        return loop.run_until_complete(
            self.execute(query, limit)
        )
