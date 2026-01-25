"""Domain knowledge service for managing glossary and column value codes."""

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import chromadb
from chromadb.config import Settings as ChromaSettings
from sqlalchemy import select, and_, or_, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.db_models import DomainGlossaryModel, ColumnValueCodeModel
from app.models.domain_knowledge import (
    DomainGlossaryCreate,
    DomainGlossaryUpdate,
    DomainGlossaryResponse,
    ColumnValueCodeCreate,
    ColumnValueCodeUpdate,
    ColumnValueCodeResponse,
    DomainContextResponse,
)
from app.services.database import get_session

logger = logging.getLogger(__name__)

# ChromaDB collection for glossary embeddings
_glossary_collection = None
_glossary_chroma_client = None


def _init_glossary_vector_store():
    """Initialize ChromaDB for glossary embeddings."""
    global _glossary_chroma_client, _glossary_collection

    if _glossary_collection is not None:
        return _glossary_collection

    settings = get_settings()

    try:
        # Try connecting to ChromaDB server first
        _glossary_chroma_client = chromadb.HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        _glossary_chroma_client.heartbeat()
        _glossary_collection = _glossary_chroma_client.get_or_create_collection(
            name="domain_glossary_embeddings",
            metadata={"description": "Domain glossary term embeddings"},
        )
        logger.info("Glossary ChromaDB initialized (server)")
    except Exception as e:
        logger.warning(f"ChromaDB server connection failed: {e}")
        try:
            import os
            persist_dir = settings.chroma_persist_directory
            os.makedirs(persist_dir, exist_ok=True)
            _glossary_chroma_client = chromadb.PersistentClient(
                path=persist_dir,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            _glossary_collection = _glossary_chroma_client.get_or_create_collection(
                name="domain_glossary_embeddings",
                metadata={"description": "Domain glossary term embeddings"},
            )
            logger.info(f"Glossary ChromaDB initialized (persistent): {persist_dir}")
        except Exception as e2:
            logger.warning(f"ChromaDB persistent client failed: {e2}")
            _glossary_chroma_client = chromadb.Client()
            _glossary_collection = _glossary_chroma_client.get_or_create_collection(
                name="domain_glossary_embeddings",
                metadata={"description": "Domain glossary term embeddings"},
            )
            logger.info("Using in-memory ChromaDB for glossary (data will be lost on restart)")

    return _glossary_collection


def _generate_embedding(text: str) -> List[float]:
    """Generate embedding for text using OpenAI."""
    from openai import OpenAI

    settings = get_settings()
    client = OpenAI(api_key=settings.openai_api_key)

    response = client.embeddings.create(
        input=text,
        model=settings.embedding_model,
    )
    return response.data[0].embedding


def _build_glossary_doc_text(entry: DomainGlossaryModel) -> str:
    """Build document text for glossary entry embedding."""
    parts = [f"Term: {entry.term}"]

    if entry.full_name:
        parts.append(f"Full name: {entry.full_name}")

    parts.append(f"Definition: {entry.definition}")

    if entry.category:
        parts.append(f"Category: {entry.category}")

    if entry.formula:
        parts.append(f"Formula: {entry.formula}")

    if entry.keywords:
        parts.append(f"Keywords: {', '.join(entry.keywords)}")

    if entry.related_tables:
        parts.append(f"Related tables: {', '.join(entry.related_tables)}")

    return ". ".join(parts)


class DomainKnowledgeService:
    """Service for managing domain knowledge (glossary and column value codes)."""

    def __init__(self, target_id: Optional[str] = None):
        self.target_id = target_id

    # =========================================================================
    # Domain Glossary CRUD
    # =========================================================================

    async def list_glossary(
        self,
        include_inactive: bool = False,
        category: Optional[str] = None,
        search: Optional[str] = None,
    ) -> List[DomainGlossaryResponse]:
        """List all domain glossary entries.

        Args:
            include_inactive: Whether to include inactive entries
            category: Filter by category
            search: Search term for term/definition

        Returns:
            List of DomainGlossaryResponse
        """
        async with await get_session() as session:
            query = select(DomainGlossaryModel)

            # Filter by target
            if self.target_id:
                query = query.where(
                    or_(
                        DomainGlossaryModel.target_id == self.target_id,
                        DomainGlossaryModel.target_id.is_(None)  # Include global entries
                    )
                )

            if not include_inactive:
                query = query.where(DomainGlossaryModel.is_active == True)

            if category:
                query = query.where(DomainGlossaryModel.category == category)

            if search:
                search_pattern = f"%{search}%"
                query = query.where(
                    or_(
                        DomainGlossaryModel.term.ilike(search_pattern),
                        DomainGlossaryModel.full_name.ilike(search_pattern),
                        DomainGlossaryModel.definition.ilike(search_pattern),
                    )
                )

            query = query.order_by(DomainGlossaryModel.term)

            result = await session.execute(query)
            entries = result.scalars().all()

            return [DomainGlossaryResponse(**e.to_dict()) for e in entries]

    async def get_glossary(self, glossary_id: str) -> Optional[DomainGlossaryResponse]:
        """Get a single glossary entry by ID."""
        async with await get_session() as session:
            result = await session.execute(
                select(DomainGlossaryModel).where(DomainGlossaryModel.id == glossary_id)
            )
            entry = result.scalar_one_or_none()
            if entry:
                return DomainGlossaryResponse(**entry.to_dict())
            return None

    async def get_glossary_by_term(self, term: str) -> Optional[DomainGlossaryResponse]:
        """Get a glossary entry by term."""
        async with await get_session() as session:
            query = select(DomainGlossaryModel).where(
                DomainGlossaryModel.term.ilike(term),
                DomainGlossaryModel.is_active == True,
            )
            if self.target_id:
                query = query.where(
                    or_(
                        DomainGlossaryModel.target_id == self.target_id,
                        DomainGlossaryModel.target_id.is_(None)
                    )
                )

            result = await session.execute(query)
            entry = result.scalar_one_or_none()
            if entry:
                return DomainGlossaryResponse(**entry.to_dict())
            return None

    async def create_glossary(
        self, create: DomainGlossaryCreate
    ) -> DomainGlossaryResponse:
        """Create a new glossary entry."""
        async with await get_session() as session:
            entry = DomainGlossaryModel(
                target_id=self.target_id,
                term=create.term,
                full_name=create.full_name,
                definition=create.definition,
                category=create.category,
                formula=create.formula,
                related_tables=create.related_tables,
                related_columns=create.related_columns,
                examples=create.examples,
                keywords=create.keywords,
            )
            session.add(entry)
            await session.commit()
            await session.refresh(entry)

            return DomainGlossaryResponse(**entry.to_dict())

    async def update_glossary(
        self, glossary_id: str, update: DomainGlossaryUpdate
    ) -> Optional[DomainGlossaryResponse]:
        """Update an existing glossary entry."""
        async with await get_session() as session:
            result = await session.execute(
                select(DomainGlossaryModel).where(DomainGlossaryModel.id == glossary_id)
            )
            entry = result.scalar_one_or_none()

            if not entry:
                return None

            # Update fields
            if update.term is not None:
                entry.term = update.term
            if update.full_name is not None:
                entry.full_name = update.full_name
            if update.definition is not None:
                entry.definition = update.definition
            if update.category is not None:
                entry.category = update.category
            if update.formula is not None:
                entry.formula = update.formula
            if update.related_tables is not None:
                entry.related_tables = update.related_tables
            if update.related_columns is not None:
                entry.related_columns = update.related_columns
            if update.examples is not None:
                entry.examples = update.examples
            if update.keywords is not None:
                entry.keywords = update.keywords
            if update.is_active is not None:
                entry.is_active = update.is_active

            await session.commit()
            await session.refresh(entry)

            return DomainGlossaryResponse(**entry.to_dict())

    async def delete_glossary(self, glossary_id: str) -> bool:
        """Soft delete a glossary entry."""
        async with await get_session() as session:
            result = await session.execute(
                select(DomainGlossaryModel).where(DomainGlossaryModel.id == glossary_id)
            )
            entry = result.scalar_one_or_none()

            if not entry:
                return False

            entry.is_active = False
            await session.commit()
            return True

    # =========================================================================
    # Column Value Codes CRUD
    # =========================================================================

    async def list_column_codes(
        self,
        table_name: Optional[str] = None,
        column_name: Optional[str] = None,
        include_inactive: bool = False,
    ) -> List[ColumnValueCodeResponse]:
        """List column value codes."""
        async with await get_session() as session:
            query = select(ColumnValueCodeModel)

            # Filter by target
            if self.target_id:
                query = query.where(
                    or_(
                        ColumnValueCodeModel.target_id == self.target_id,
                        ColumnValueCodeModel.target_id.is_(None)
                    )
                )

            if not include_inactive:
                query = query.where(ColumnValueCodeModel.is_active == True)

            if table_name:
                query = query.where(ColumnValueCodeModel.table_name == table_name)

            if column_name:
                query = query.where(ColumnValueCodeModel.column_name == column_name)

            query = query.order_by(
                ColumnValueCodeModel.table_name,
                ColumnValueCodeModel.column_name,
                ColumnValueCodeModel.sort_order,
            )

            result = await session.execute(query)
            codes = result.scalars().all()

            return [ColumnValueCodeResponse(**c.to_dict()) for c in codes]

    async def get_column_code(self, code_id: str) -> Optional[ColumnValueCodeResponse]:
        """Get a single column value code by ID."""
        async with await get_session() as session:
            result = await session.execute(
                select(ColumnValueCodeModel).where(ColumnValueCodeModel.id == code_id)
            )
            code = result.scalar_one_or_none()
            if code:
                return ColumnValueCodeResponse(**code.to_dict())
            return None

    async def get_codes_for_column(
        self, table_name: str, column_name: str
    ) -> List[ColumnValueCodeResponse]:
        """Get all codes for a specific table/column."""
        async with await get_session() as session:
            query = select(ColumnValueCodeModel).where(
                ColumnValueCodeModel.table_name == table_name,
                ColumnValueCodeModel.column_name == column_name,
                ColumnValueCodeModel.is_active == True,
            )
            if self.target_id:
                query = query.where(
                    or_(
                        ColumnValueCodeModel.target_id == self.target_id,
                        ColumnValueCodeModel.target_id.is_(None)
                    )
                )

            query = query.order_by(ColumnValueCodeModel.sort_order)

            result = await session.execute(query)
            codes = result.scalars().all()

            return [ColumnValueCodeResponse(**c.to_dict()) for c in codes]

    async def create_column_code(
        self, create: ColumnValueCodeCreate
    ) -> ColumnValueCodeResponse:
        """Create a new column value code."""
        async with await get_session() as session:
            code = ColumnValueCodeModel(
                target_id=self.target_id,
                table_name=create.table_name,
                column_name=create.column_name,
                code_value=create.code_value,
                display_name=create.display_name,
                description=create.description,
                sort_order=create.sort_order or 0,
            )
            session.add(code)
            await session.commit()
            await session.refresh(code)

            return ColumnValueCodeResponse(**code.to_dict())

    async def create_column_codes_bulk(
        self,
        table_name: str,
        column_name: str,
        codes: List[Dict[str, Any]],
    ) -> List[ColumnValueCodeResponse]:
        """Bulk create column value codes for a table/column."""
        async with await get_session() as session:
            created = []
            for i, code_data in enumerate(codes):
                code = ColumnValueCodeModel(
                    target_id=self.target_id,
                    table_name=table_name,
                    column_name=column_name,
                    code_value=code_data.get("code_value", ""),
                    display_name=code_data.get("display_name"),
                    description=code_data.get("description"),
                    sort_order=code_data.get("sort_order", i),
                )
                session.add(code)
                created.append(code)

            await session.commit()

            # Refresh all and return
            result = []
            for code in created:
                await session.refresh(code)
                result.append(ColumnValueCodeResponse(**code.to_dict()))

            return result

    async def update_column_code(
        self, code_id: str, update: ColumnValueCodeUpdate
    ) -> Optional[ColumnValueCodeResponse]:
        """Update an existing column value code."""
        async with await get_session() as session:
            result = await session.execute(
                select(ColumnValueCodeModel).where(ColumnValueCodeModel.id == code_id)
            )
            code = result.scalar_one_or_none()

            if not code:
                return None

            if update.display_name is not None:
                code.display_name = update.display_name
            if update.description is not None:
                code.description = update.description
            if update.sort_order is not None:
                code.sort_order = update.sort_order
            if update.is_active is not None:
                code.is_active = update.is_active

            await session.commit()
            await session.refresh(code)

            return ColumnValueCodeResponse(**code.to_dict())

    async def delete_column_code(self, code_id: str) -> bool:
        """Soft delete a column value code."""
        async with await get_session() as session:
            result = await session.execute(
                select(ColumnValueCodeModel).where(ColumnValueCodeModel.id == code_id)
            )
            code = result.scalar_one_or_none()

            if not code:
                return False

            code.is_active = False
            await session.commit()
            return True

    # =========================================================================
    # Search and Context Building
    # =========================================================================

    async def search_glossary(
        self,
        query: str,
        limit: int = 5,
    ) -> List[DomainGlossaryResponse]:
        """Search glossary entries by matching terms and keywords.

        This performs a simple keyword-based search. For production,
        consider adding vector embeddings for semantic search.

        Args:
            query: User query string
            limit: Maximum number of results

        Returns:
            List of matching glossary entries
        """
        async with await get_session() as session:
            # Extract potential terms from query
            # Split by common delimiters and spaces
            query_terms = set(re.findall(r'\b\w+\b', query.upper()))

            # Build query to find matching entries
            db_query = select(DomainGlossaryModel).where(
                DomainGlossaryModel.is_active == True
            )

            if self.target_id:
                db_query = db_query.where(
                    or_(
                        DomainGlossaryModel.target_id == self.target_id,
                        DomainGlossaryModel.target_id.is_(None)
                    )
                )

            result = await session.execute(db_query)
            all_entries = result.scalars().all()

            # Score entries based on term matches
            scored_entries = []
            for entry in all_entries:
                score = 0

                # Check if term matches
                entry_term_upper = entry.term.upper()
                if entry_term_upper in query_terms:
                    score += 10  # Exact term match
                elif entry_term_upper in query.upper():
                    score += 5  # Term appears in query

                # Check keywords
                entry_keywords = [k.upper() for k in (entry.keywords or [])]
                for keyword in entry_keywords:
                    if keyword in query_terms:
                        score += 3
                    elif keyword in query.upper():
                        score += 1

                # Check full_name
                if entry.full_name:
                    full_name_terms = set(entry.full_name.upper().split())
                    common = query_terms & full_name_terms
                    score += len(common) * 2

                if score > 0:
                    scored_entries.append((entry, score))

            # Sort by score and return top results
            scored_entries.sort(key=lambda x: x[1], reverse=True)
            top_entries = [e[0] for e in scored_entries[:limit]]

            return [DomainGlossaryResponse(**e.to_dict()) for e in top_entries]

    async def get_column_codes_for_tables(
        self,
        table_names: List[str],
    ) -> Dict[str, Dict[str, List[ColumnValueCodeResponse]]]:
        """Get all column codes for specified tables.

        Returns:
            Dict[table_name, Dict[column_name, List[codes]]]
        """
        async with await get_session() as session:
            query = select(ColumnValueCodeModel).where(
                ColumnValueCodeModel.table_name.in_(table_names),
                ColumnValueCodeModel.is_active == True,
            )

            if self.target_id:
                query = query.where(
                    or_(
                        ColumnValueCodeModel.target_id == self.target_id,
                        ColumnValueCodeModel.target_id.is_(None)
                    )
                )

            query = query.order_by(
                ColumnValueCodeModel.table_name,
                ColumnValueCodeModel.column_name,
                ColumnValueCodeModel.sort_order,
            )

            result = await session.execute(query)
            codes = result.scalars().all()

            # Group by table/column
            grouped: Dict[str, Dict[str, List[ColumnValueCodeResponse]]] = {}
            for code in codes:
                if code.table_name not in grouped:
                    grouped[code.table_name] = {}
                if code.column_name not in grouped[code.table_name]:
                    grouped[code.table_name][code.column_name] = []
                grouped[code.table_name][code.column_name].append(
                    ColumnValueCodeResponse(**code.to_dict())
                )

            return grouped

    async def search_column_codes_by_display_name(
        self,
        query: str,
        limit: int = 10,
    ) -> List[ColumnValueCodeResponse]:
        """Search column value codes by display_name or description.

        사용자가 한국어로 검색했을 때 (예: "전자제품") 해당하는
        코드 값을 찾아 관련 테이블 정보를 반환합니다.

        Args:
            query: 검색어 (한국어 display_name 또는 영어 code_value)
            limit: 최대 반환 개수

        Returns:
            List of matching ColumnValueCodeResponse
        """
        async with await get_session() as session:
            # Search in display_name, description, and code_value
            search_pattern = f"%{query}%"

            db_query = select(ColumnValueCodeModel).where(
                ColumnValueCodeModel.is_active == True,
                or_(
                    ColumnValueCodeModel.display_name.ilike(search_pattern),
                    ColumnValueCodeModel.description.ilike(search_pattern),
                    ColumnValueCodeModel.code_value.ilike(search_pattern),
                )
            )

            if self.target_id:
                db_query = db_query.where(
                    or_(
                        ColumnValueCodeModel.target_id == self.target_id,
                        ColumnValueCodeModel.target_id.is_(None)
                    )
                )

            db_query = db_query.order_by(
                ColumnValueCodeModel.table_name,
                ColumnValueCodeModel.column_name,
                ColumnValueCodeModel.sort_order,
            ).limit(limit)

            result = await session.execute(db_query)
            codes = result.scalars().all()

            return [ColumnValueCodeResponse(**c.to_dict()) for c in codes]

    async def build_domain_context(
        self,
        query: str,
        schema_tables: List[str],
        include_glossary: bool = True,
        include_column_codes: bool = True,
        glossary_limit: int = 5,
        pre_matched_glossary: Optional[List[DomainGlossaryResponse]] = None,
    ) -> DomainContextResponse:
        """Build domain context string for SQL generation prompt.

        Args:
            query: User query
            schema_tables: List of tables that will be used in SQL
            include_glossary: Whether to include glossary terms
            include_column_codes: Whether to include column codes
            glossary_limit: Maximum glossary entries to include
            pre_matched_glossary: Pre-searched glossary entries from glossary_pre_search_node
                                  If provided, skips redundant glossary search

        Returns:
            DomainContextResponse with context string and matched items
        """
        context_parts = []
        matched_glossary = []
        matched_column_codes = []

        # Search glossary (or use pre-matched results to avoid duplicate search)
        if include_glossary:
            if pre_matched_glossary is not None:
                # Use pre-matched results from glossary_pre_search_node
                glossary_entries = pre_matched_glossary[:glossary_limit]
                logger.debug(f"Using {len(glossary_entries)} pre-matched glossary entries (skipped search)")
            else:
                # Fallback: search glossary if no pre-matched results
                glossary_entries = await self.search_glossary(query, limit=glossary_limit)
            matched_glossary = glossary_entries

            if glossary_entries:
                context_parts.append("## 도메인 용어 및 규칙\n")
                context_parts.append("### 관련 용어")

                for entry in glossary_entries:
                    term_line = f"- **{entry.term}**"
                    if entry.full_name:
                        term_line += f" ({entry.full_name})"
                    term_line += f": {entry.definition}"
                    context_parts.append(term_line)

                    if entry.formula:
                        context_parts.append(f"  - 수식: `{entry.formula}`")

                    if entry.related_tables:
                        context_parts.append(f"  - 관련 테이블: {', '.join(entry.related_tables)}")

                    # usage_guide가 있으면 CRITICAL 마킹으로 강조 표시
                    if entry.usage_guide:
                        context_parts.append(f"  - ⚠️ **[CRITICAL] 사용 규칙**: {entry.usage_guide}")

                context_parts.append("")

        # Get column codes for schema tables
        if include_column_codes and schema_tables:
            column_codes = await self.get_column_codes_for_tables(schema_tables)

            if column_codes:
                context_parts.append("### 컬럼 값 코드")

                for table_name, columns in column_codes.items():
                    for column_name, codes in columns.items():
                        context_parts.append(f"- **{table_name}.{column_name}**:")
                        for code in codes:
                            code_line = f"  - '{code.code_value}'"
                            if code.display_name:
                                code_line += f" = {code.display_name}"
                            if code.description:
                                code_line += f" ({code.description})"
                            context_parts.append(code_line)
                            matched_column_codes.append(code)

                context_parts.append("")

        context = "\n".join(context_parts) if context_parts else ""

        return DomainContextResponse(
            context=context,
            matched_glossary=matched_glossary,
            matched_column_codes=matched_column_codes,
        )

    async def get_distinct_table_columns(self) -> List[Dict[str, str]]:
        """Get distinct table/column combinations that have codes defined."""
        async with await get_session() as session:
            query = select(
                ColumnValueCodeModel.table_name,
                ColumnValueCodeModel.column_name,
            ).where(ColumnValueCodeModel.is_active == True).distinct()

            if self.target_id:
                query = query.where(
                    or_(
                        ColumnValueCodeModel.target_id == self.target_id,
                        ColumnValueCodeModel.target_id.is_(None)
                    )
                )

            result = await session.execute(query)
            rows = result.all()

            return [
                {"table_name": row[0], "column_name": row[1]}
                for row in rows
            ]

    # =========================================================================
    # Vector Search (Semantic)
    # =========================================================================

    async def store_glossary_embedding(self, entry_id: str) -> bool:
        """Store or update embedding for a glossary entry in ChromaDB.

        Args:
            entry_id: Glossary entry ID

        Returns:
            True if successful
        """
        async with await get_session() as session:
            result = await session.execute(
                select(DomainGlossaryModel).where(DomainGlossaryModel.id == entry_id)
            )
            entry = result.scalar_one_or_none()

            if not entry:
                return False

            try:
                collection = _init_glossary_vector_store()
                doc_text = _build_glossary_doc_text(entry)
                embedding = _generate_embedding(doc_text)

                # Build metadata
                metadata = {
                    "term": entry.term,
                    "target_id": str(entry.target_id) if entry.target_id else "global",
                    "category": entry.category or "",
                }

                collection.upsert(
                    documents=[doc_text],
                    metadatas=[metadata],
                    ids=[str(entry.id)],
                    embeddings=[embedding],
                )

                logger.info(f"Stored embedding for glossary entry: {entry.term}")
                return True

            except Exception as e:
                logger.error(f"Failed to store glossary embedding: {e}")
                return False

    async def search_glossary_semantic(
        self,
        query: str,
        limit: int = 5,
        min_similarity: float = 0.3,
    ) -> List[Tuple[DomainGlossaryResponse, float]]:
        """Search glossary entries using semantic similarity.

        Args:
            query: User query string
            limit: Maximum number of results
            min_similarity: Minimum similarity threshold (0-1)

        Returns:
            List of (entry, similarity_score) tuples
        """
        try:
            collection = _init_glossary_vector_store()

            # Check if collection has any data
            if collection.count() == 0:
                logger.warning("Glossary vector store is empty, falling back to keyword search")
                entries = await self.search_glossary(query, limit=limit)
                return [(e, 0.5) for e in entries]  # Return with default score

            # Generate query embedding
            query_embedding = _generate_embedding(query)

            # Build where filter for target
            where_filter = None
            if self.target_id:
                where_filter = {
                    "$or": [
                        {"target_id": str(self.target_id)},
                        {"target_id": "global"},
                    ]
                }

            # Search ChromaDB
            results = collection.query(
                query_embeddings=[query_embedding],
                n_results=limit,
                include=["documents", "metadatas", "distances"],
                where=where_filter,
            )

            # Get full entries from database
            matched_entries = []
            if results["ids"] and results["ids"][0]:
                entry_ids = results["ids"][0]
                distances = results["distances"][0] if results["distances"] else []

                async with await get_session() as session:
                    for i, entry_id in enumerate(entry_ids):
                        result = await session.execute(
                            select(DomainGlossaryModel).where(
                                DomainGlossaryModel.id == entry_id,
                                DomainGlossaryModel.is_active == True,
                            )
                        )
                        entry = result.scalar_one_or_none()

                        if entry:
                            # Convert distance to similarity (1 - distance for cosine)
                            similarity = 1 - distances[i] if i < len(distances) else 0.5

                            if similarity >= min_similarity:
                                matched_entries.append((
                                    DomainGlossaryResponse(**entry.to_dict()),
                                    similarity,
                                ))

            return matched_entries

        except Exception as e:
            logger.error(f"Semantic search failed, falling back to keyword search: {e}")
            entries = await self.search_glossary(query, limit=limit)
            return [(e, 0.5) for e in entries]

    async def rebuild_all_embeddings(self) -> int:
        """Rebuild all glossary embeddings in ChromaDB.

        Returns:
            Number of embeddings created
        """
        async with await get_session() as session:
            query = select(DomainGlossaryModel).where(
                DomainGlossaryModel.is_active == True
            )

            if self.target_id:
                query = query.where(
                    or_(
                        DomainGlossaryModel.target_id == self.target_id,
                        DomainGlossaryModel.target_id.is_(None)
                    )
                )

            result = await session.execute(query)
            entries = result.scalars().all()

            count = 0
            for entry in entries:
                try:
                    collection = _init_glossary_vector_store()
                    doc_text = _build_glossary_doc_text(entry)
                    embedding = _generate_embedding(doc_text)

                    metadata = {
                        "term": entry.term,
                        "target_id": str(entry.target_id) if entry.target_id else "global",
                        "category": entry.category or "",
                    }

                    collection.upsert(
                        documents=[doc_text],
                        metadatas=[metadata],
                        ids=[str(entry.id)],
                        embeddings=[embedding],
                    )
                    count += 1
                except Exception as e:
                    logger.error(f"Failed to rebuild embedding for {entry.term}: {e}")

            logger.info(f"Rebuilt {count} glossary embeddings")
            return count

    # =========================================================================
    # Auto Column Code Extraction
    # =========================================================================

    async def auto_extract_column_codes(
        self,
        table_name: str,
        column_name: str,
        max_distinct_values: int = 50,
    ) -> List[Dict[str, Any]]:
        """Analyze a column and extract distinct values as potential codes.

        This queries the target database to find distinct values in the column.
        Only works for columns with a reasonable number of distinct values.

        Args:
            table_name: Table name to analyze
            column_name: Column name to analyze
            max_distinct_values: Maximum number of distinct values to consider

        Returns:
            List of suggested column codes with value and sample count
        """
        if not self.target_id:
            raise ValueError("target_id is required for auto extraction")

        from app.services.database import get_target_session
        from app.models.db_models import TargetDatabaseModel

        # Get target database connection info
        async with await get_session() as session:
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.id == self.target_id
                )
            )
            target = result.scalar_one_or_none()

            if not target:
                raise ValueError(f"Target database not found: {self.target_id}")

        # Query the target database for distinct values
        try:
            async with await get_target_session(self.target_id) as target_session:
                # First check how many distinct values exist
                count_query = text(f"""
                    SELECT COUNT(DISTINCT "{column_name}")
                    FROM "{table_name}"
                    WHERE "{column_name}" IS NOT NULL
                """)
                count_result = await target_session.execute(count_query)
                distinct_count = count_result.scalar()

                if distinct_count is None or distinct_count > max_distinct_values:
                    logger.info(
                        f"Column {table_name}.{column_name} has too many distinct values "
                        f"({distinct_count or 'unknown'}), skipping auto extraction"
                    )
                    return []

                # Get distinct values with counts
                values_query = text(f"""
                    SELECT "{column_name}" as code_value, COUNT(*) as count
                    FROM "{table_name}"
                    WHERE "{column_name}" IS NOT NULL
                    GROUP BY "{column_name}"
                    ORDER BY COUNT(*) DESC
                    LIMIT {max_distinct_values}
                """)
                values_result = await target_session.execute(values_query)
                rows = values_result.fetchall()

                suggestions = []
                for i, row in enumerate(rows):
                    code_value = str(row[0]) if row[0] is not None else ""
                    count = row[1]

                    suggestions.append({
                        "code_value": code_value,
                        "display_name": None,  # User needs to provide
                        "description": None,  # User needs to provide
                        "sample_count": count,
                        "sort_order": i,
                    })

                logger.info(
                    f"Extracted {len(suggestions)} distinct values from "
                    f"{table_name}.{column_name}"
                )
                return suggestions

        except Exception as e:
            logger.error(f"Failed to auto extract column codes: {e}")
            raise

    async def suggest_code_columns(
        self,
        max_distinct_values: int = 30,
    ) -> List[Dict[str, Any]]:
        """Suggest columns that might benefit from code definitions.

        Analyzes all tables in the target database to find columns with
        a small number of distinct string/varchar values that could be codes.

        Args:
            max_distinct_values: Maximum distinct values for a column to be considered

        Returns:
            List of suggested columns with table_name, column_name, distinct_count
        """
        if not self.target_id:
            raise ValueError("target_id is required for code column suggestions")

        from app.services.database import get_target_session
        from app.models.db_models import TargetDatabaseModel

        async with await get_session() as session:
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.id == self.target_id
                )
            )
            target = result.scalar_one_or_none()

            if not target:
                raise ValueError(f"Target database not found: {self.target_id}")

        try:
            async with await get_target_session(self.target_id) as target_session:
                # Query to find columns with few distinct values
                # This query works for PostgreSQL
                query = text("""
                    SELECT
                        t.table_name,
                        c.column_name,
                        c.data_type
                    FROM information_schema.tables t
                    JOIN information_schema.columns c
                        ON t.table_name = c.table_name
                        AND t.table_schema = c.table_schema
                    WHERE t.table_schema = 'public'
                        AND t.table_type = 'BASE TABLE'
                        AND c.data_type IN ('character varying', 'varchar', 'text', 'character', 'char')
                    ORDER BY t.table_name, c.column_name
                """)

                result = await target_session.execute(query)
                columns = result.fetchall()

                suggestions = []
                for row in columns:
                    table_name, column_name, data_type = row

                    # Check distinct count for this column
                    try:
                        count_query = text(f"""
                            SELECT COUNT(DISTINCT "{column_name}")
                            FROM "{table_name}"
                            WHERE "{column_name}" IS NOT NULL
                        """)
                        count_result = await target_session.execute(count_query)
                        distinct_count = count_result.scalar()

                        if distinct_count and 2 <= distinct_count <= max_distinct_values:
                            suggestions.append({
                                "table_name": table_name,
                                "column_name": column_name,
                                "data_type": data_type,
                                "distinct_count": distinct_count,
                            })
                    except Exception:
                        # Skip columns that can't be queried
                        continue

                logger.info(f"Found {len(suggestions)} columns suitable for code definitions")
                return suggestions

        except Exception as e:
            logger.error(f"Failed to suggest code columns: {e}")
            raise


# Global service instance
_domain_knowledge_service: Optional[DomainKnowledgeService] = None


def get_domain_knowledge_service(target_id: Optional[str] = None) -> DomainKnowledgeService:
    """Get a domain knowledge service instance.

    Args:
        target_id: Target database ID. If provided, returns target-specific instance.

    Returns:
        DomainKnowledgeService instance
    """
    if target_id:
        return DomainKnowledgeService(target_id=target_id)

    global _domain_knowledge_service
    if _domain_knowledge_service is None:
        _domain_knowledge_service = DomainKnowledgeService()
    return _domain_knowledge_service
