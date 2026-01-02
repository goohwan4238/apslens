"""Keyword mapping service with CRUD operations, caching, and hybrid search."""

import time
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db_models import KeywordMappingModel, KeywordMappingHistoryModel
from app.models.keyword_mapping import (
    KeywordMappingCreate,
    KeywordMappingUpdate,
    KeywordMappingResponse,
    KeywordMappingHistoryResponse,
    HybridSearchResult,
)
from app.services.database import get_session


class KeywordMappingCache:
    """In-memory cache for keyword mappings with synonym index."""

    def __init__(self, ttl_seconds: int = 300):  # 5 minutes default
        self._mappings: Dict[str, Dict[str, Any]] = {}  # canonical_keyword -> mapping data
        self._synonym_index: Dict[str, str] = {}  # synonym -> canonical_keyword
        self._timestamps: Dict[str, float] = {}
        self._ttl = ttl_seconds
        self._last_full_refresh: float = 0

    def get(self, canonical_keyword: str) -> Optional[Dict[str, Any]]:
        """Get cached mapping if not expired."""
        if canonical_keyword not in self._mappings:
            return None
        if time.time() - self._timestamps.get(canonical_keyword, 0) > self._ttl:
            self.invalidate(canonical_keyword)
            return None
        return self._mappings[canonical_keyword]

    def set(self, canonical_keyword: str, value: Dict[str, Any]) -> None:
        """Cache a mapping and update synonym index."""
        self._mappings[canonical_keyword] = value
        self._timestamps[canonical_keyword] = time.time()

        # Update synonym index
        synonyms = value.get("synonyms", [])
        for synonym in synonyms:
            self._synonym_index[synonym.lower()] = canonical_keyword
        # Also index the canonical keyword itself
        self._synonym_index[canonical_keyword.lower()] = canonical_keyword

    def invalidate(self, canonical_keyword: str) -> None:
        """Invalidate a cached mapping."""
        if canonical_keyword in self._mappings:
            # Remove from synonym index
            synonyms = self._mappings[canonical_keyword].get("synonyms", [])
            for synonym in synonyms:
                self._synonym_index.pop(synonym.lower(), None)
            self._synonym_index.pop(canonical_keyword.lower(), None)

        self._mappings.pop(canonical_keyword, None)
        self._timestamps.pop(canonical_keyword, None)

    def invalidate_all(self) -> None:
        """Clear all cached mappings."""
        self._mappings.clear()
        self._synonym_index.clear()
        self._timestamps.clear()
        self._last_full_refresh = 0

    def needs_refresh(self) -> bool:
        """Check if full cache refresh is needed."""
        return time.time() - self._last_full_refresh > self._ttl

    def mark_refreshed(self) -> None:
        """Mark that full cache has been refreshed."""
        self._last_full_refresh = time.time()

    def find_by_term(self, term: str) -> Optional[str]:
        """Find canonical keyword by synonym or canonical keyword.

        Args:
            term: Search term (synonym or canonical keyword)

        Returns:
            Canonical keyword if found, None otherwise
        """
        return self._synonym_index.get(term.lower())

    def get_all_mappings(self) -> Dict[str, Dict[str, Any]]:
        """Get all cached mappings."""
        return self._mappings.copy()

    def get_mapped_tables(self, canonical_keyword: str) -> List[str]:
        """Get mapped tables for a canonical keyword."""
        mapping = self.get(canonical_keyword)
        if mapping:
            return mapping.get("mapped_tables", [])
        return []


# Global cache instance
_keyword_cache = KeywordMappingCache()


class KeywordMappingService:
    """Service for managing keyword mappings with database persistence and caching."""

    def __init__(self, target_id: Optional[str] = None):
        self._initialized = False
        self.target_id = target_id

    async def ensure_cache_loaded(self) -> None:
        """Ensure cache is loaded with all active mappings."""
        global _keyword_cache

        if not _keyword_cache.needs_refresh():
            return

        async with await get_session() as session:
            result = await session.execute(
                select(KeywordMappingModel).where(KeywordMappingModel.is_active == True)
            )
            mappings = result.scalars().all()

            _keyword_cache.invalidate_all()
            for mapping in mappings:
                _keyword_cache.set(mapping.canonical_keyword, mapping.to_dict())

            _keyword_cache.mark_refreshed()
            print(f"KeywordMappingCache loaded: {len(mappings)} mappings")

    async def get_mapping(
        self, canonical_keyword: str, use_cache: bool = True
    ) -> Optional[KeywordMappingResponse]:
        """Get a keyword mapping by canonical keyword.

        Args:
            canonical_keyword: Canonical keyword
            use_cache: Whether to use cache (default True)

        Returns:
            KeywordMappingResponse or None if not found
        """
        # Check cache first
        if use_cache:
            cached = _keyword_cache.get(canonical_keyword)
            if cached:
                return KeywordMappingResponse(**cached)

        async with await get_session() as session:
            result = await session.execute(
                select(KeywordMappingModel).where(
                    KeywordMappingModel.canonical_keyword == canonical_keyword,
                    KeywordMappingModel.is_active == True,
                )
            )
            mapping = result.scalar_one_or_none()

            if mapping:
                # Get current version
                version_result = await session.execute(
                    select(func.max(KeywordMappingHistoryModel.version)).where(
                        KeywordMappingHistoryModel.keyword_mapping_id == mapping.id
                    )
                )
                current_version = version_result.scalar() or 1

                response_data = {
                    **mapping.to_dict(),
                    "current_version": current_version,
                }

                # Cache it
                if use_cache:
                    _keyword_cache.set(canonical_keyword, response_data)

                return KeywordMappingResponse(**response_data)

        return None

    async def list_mappings(
        self, include_inactive: bool = False
    ) -> List[KeywordMappingResponse]:
        """List all keyword mappings.

        Args:
            include_inactive: Whether to include inactive mappings

        Returns:
            List of KeywordMappingResponse
        """
        async with await get_session() as session:
            query = select(KeywordMappingModel)
            if not include_inactive:
                query = query.where(KeywordMappingModel.is_active == True)
            # Filter by target_id if specified
            if self.target_id:
                query = query.where(KeywordMappingModel.target_id == self.target_id)
            query = query.order_by(KeywordMappingModel.priority.desc(), KeywordMappingModel.canonical_keyword)

            result = await session.execute(query)
            mappings = result.scalars().all()

            responses = []
            for mapping in mappings:
                # Get current version for each mapping
                version_result = await session.execute(
                    select(func.max(KeywordMappingHistoryModel.version)).where(
                        KeywordMappingHistoryModel.keyword_mapping_id == mapping.id
                    )
                )
                current_version = version_result.scalar() or 1

                responses.append(
                    KeywordMappingResponse(
                        **mapping.to_dict(),
                        current_version=current_version,
                    )
                )

            return responses

    async def create_mapping(self, create: KeywordMappingCreate) -> KeywordMappingResponse:
        """Create a new keyword mapping.

        Args:
            create: Keyword mapping creation data

        Returns:
            Created KeywordMappingResponse
        """
        async with await get_session() as session:
            mapping = KeywordMappingModel(
                canonical_keyword=create.canonical_keyword,
                synonyms=create.synonyms,
                mapped_tables=create.mapped_tables,
                priority=create.priority,
                description=create.description,
                metadata_=create.metadata or {},
                target_id=self.target_id,
            )
            session.add(mapping)
            await session.commit()
            await session.refresh(mapping)

            # Create initial history entry
            history = KeywordMappingHistoryModel(
                keyword_mapping_id=mapping.id,
                version=1,
                synonyms=mapping.synonyms,
                mapped_tables=mapping.mapped_tables,
                priority=mapping.priority,
                change_reason="Initial creation",
            )
            session.add(history)
            await session.commit()

            response = KeywordMappingResponse(
                **mapping.to_dict(),
                current_version=1,
            )

            # Update cache
            _keyword_cache.set(mapping.canonical_keyword, response.model_dump())

            return response

    async def update_mapping(
        self,
        canonical_keyword: str,
        update: KeywordMappingUpdate,
    ) -> Optional[KeywordMappingResponse]:
        """Update a keyword mapping and create history entry.

        Args:
            canonical_keyword: Canonical keyword
            update: Update data

        Returns:
            Updated KeywordMappingResponse or None if not found
        """
        async with await get_session() as session:
            result = await session.execute(
                select(KeywordMappingModel).where(
                    KeywordMappingModel.canonical_keyword == canonical_keyword
                )
            )
            mapping = result.scalar_one_or_none()

            if not mapping:
                return None

            # Get current version
            version_result = await session.execute(
                select(func.max(KeywordMappingHistoryModel.version)).where(
                    KeywordMappingHistoryModel.keyword_mapping_id == mapping.id
                )
            )
            current_version = version_result.scalar() or 0
            new_version = current_version + 1

            # Create history entry before update
            history = KeywordMappingHistoryModel(
                keyword_mapping_id=mapping.id,
                version=new_version,
                synonyms=update.synonyms if update.synonyms is not None else mapping.synonyms,
                mapped_tables=update.mapped_tables if update.mapped_tables is not None else mapping.mapped_tables,
                priority=update.priority if update.priority is not None else mapping.priority,
                change_reason=update.change_reason,
                changed_by=update.changed_by,
            )
            session.add(history)

            # Update mapping
            if update.synonyms is not None:
                mapping.synonyms = update.synonyms
            if update.mapped_tables is not None:
                mapping.mapped_tables = update.mapped_tables
            if update.priority is not None:
                mapping.priority = update.priority
            if update.description is not None:
                mapping.description = update.description
            if update.metadata is not None:
                mapping.metadata_ = update.metadata

            await session.commit()
            await session.refresh(mapping)

            # Invalidate and re-cache
            _keyword_cache.invalidate(canonical_keyword)
            response = KeywordMappingResponse(
                **mapping.to_dict(),
                current_version=new_version,
            )
            _keyword_cache.set(canonical_keyword, response.model_dump())

            return response

    async def delete_mapping(self, canonical_keyword: str) -> bool:
        """Soft delete a keyword mapping.

        Args:
            canonical_keyword: Canonical keyword

        Returns:
            True if deleted, False if not found
        """
        async with await get_session() as session:
            result = await session.execute(
                select(KeywordMappingModel).where(
                    KeywordMappingModel.canonical_keyword == canonical_keyword
                )
            )
            mapping = result.scalar_one_or_none()

            if not mapping:
                return False

            mapping.is_active = False
            await session.commit()

            # Invalidate cache
            _keyword_cache.invalidate(canonical_keyword)

            return True

    async def get_mapping_history(
        self,
        canonical_keyword: str,
        limit: int = 50,
    ) -> List[KeywordMappingHistoryResponse]:
        """Get version history for a keyword mapping.

        Args:
            canonical_keyword: Canonical keyword
            limit: Maximum number of history entries

        Returns:
            List of KeywordMappingHistoryResponse
        """
        async with await get_session() as session:
            # Get mapping
            mapping_result = await session.execute(
                select(KeywordMappingModel).where(
                    KeywordMappingModel.canonical_keyword == canonical_keyword
                )
            )
            mapping = mapping_result.scalar_one_or_none()

            if not mapping:
                return []

            # Get history
            result = await session.execute(
                select(KeywordMappingHistoryModel)
                .where(KeywordMappingHistoryModel.keyword_mapping_id == mapping.id)
                .order_by(desc(KeywordMappingHistoryModel.version))
                .limit(limit)
            )
            history = result.scalars().all()

            return [KeywordMappingHistoryResponse(**h.to_dict()) for h in history]

    async def rollback_mapping(
        self,
        canonical_keyword: str,
        version: int,
        change_reason: Optional[str] = None,
        changed_by: Optional[str] = None,
    ) -> Optional[KeywordMappingResponse]:
        """Rollback a keyword mapping to a specific version.

        Args:
            canonical_keyword: Canonical keyword
            version: Version to rollback to
            change_reason: Reason for rollback
            changed_by: Who made the rollback

        Returns:
            Updated KeywordMappingResponse or None if not found
        """
        async with await get_session() as session:
            # Get mapping
            mapping_result = await session.execute(
                select(KeywordMappingModel).where(
                    KeywordMappingModel.canonical_keyword == canonical_keyword
                )
            )
            mapping = mapping_result.scalar_one_or_none()

            if not mapping:
                return None

            # Get target version from history
            history_result = await session.execute(
                select(KeywordMappingHistoryModel).where(
                    KeywordMappingHistoryModel.keyword_mapping_id == mapping.id,
                    KeywordMappingHistoryModel.version == version,
                )
            )
            target_history = history_result.scalar_one_or_none()

            if not target_history:
                return None

            # Create update from historical version
            update = KeywordMappingUpdate(
                synonyms=target_history.synonyms,
                mapped_tables=target_history.mapped_tables,
                priority=target_history.priority,
                change_reason=change_reason or f"Rollback to version {version}",
                changed_by=changed_by,
            )

            return await self.update_mapping(canonical_keyword, update)

    async def keyword_search(self, query: str) -> List[Dict[str, Any]]:
        """Search for tables by keyword matching.

        Uses the synonym index to find matching tables.

        Args:
            query: User query string

        Returns:
            List of matched tables with scores
        """
        await self.ensure_cache_loaded()

        results: Dict[str, Dict[str, Any]] = {}
        query_terms = query.lower().split()

        for term in query_terms:
            # Direct match
            canonical = _keyword_cache.find_by_term(term)
            if canonical:
                mapping = _keyword_cache.get(canonical)
                if mapping:
                    tables = mapping.get("mapped_tables", [])
                    priority = mapping.get("priority", 10)
                    for table in tables:
                        if table not in results:
                            results[table] = {
                                "table_name": table,
                                "keyword_score": 0,
                                "matched_keywords": [],
                            }
                        # Add score based on priority (normalized 0-1)
                        results[table]["keyword_score"] += priority / 100.0
                        if canonical not in results[table]["matched_keywords"]:
                            results[table]["matched_keywords"].append(canonical)

            # Partial match check (bidirectional for Korean particles support)
            # Check both: term in keyword AND keyword in term
            # e.g., "출하량" in "출하량을" handles Korean particles (조사)
            for cached_canonical, mapping in _keyword_cache.get_all_mappings().items():
                canonical_lower = cached_canonical.lower()

                # Check canonical keyword (bidirectional)
                if term in canonical_lower or canonical_lower in term:
                    tables = mapping.get("mapped_tables", [])
                    # Higher weight if keyword is contained in term (Korean particle case)
                    weight = 0.8 if canonical_lower in term else 0.5
                    priority = mapping.get("priority", 10) * weight
                    for table in tables:
                        if table not in results:
                            results[table] = {
                                "table_name": table,
                                "keyword_score": 0,
                                "matched_keywords": [],
                            }
                        results[table]["keyword_score"] += priority / 100.0
                        if cached_canonical not in results[table]["matched_keywords"]:
                            results[table]["matched_keywords"].append(cached_canonical)

                # Check synonyms (bidirectional)
                for synonym in mapping.get("synonyms", []):
                    synonym_lower = synonym.lower()
                    if term in synonym_lower or synonym_lower in term:
                        tables = mapping.get("mapped_tables", [])
                        weight = 0.8 if synonym_lower in term else 0.5
                        priority = mapping.get("priority", 10) * weight
                        for table in tables:
                            if table not in results:
                                results[table] = {
                                    "table_name": table,
                                    "keyword_score": 0,
                                    "matched_keywords": [],
                                }
                            results[table]["keyword_score"] += priority / 100.0
                            if cached_canonical not in results[table]["matched_keywords"]:
                                results[table]["matched_keywords"].append(cached_canonical)

        # Normalize scores to 0-1 range
        max_score = max((r["keyword_score"] for r in results.values()), default=1)
        if max_score > 0:
            for result in results.values():
                result["keyword_score"] = min(1.0, result["keyword_score"] / max_score)

        return list(results.values())

    async def hybrid_search(
        self,
        query: str,
        glossary_weight: float = 0.4,
        keyword_weight: float = 0.3,
        vector_weight: float = 0.3,
        top_k: int = 5,
        target_id: Optional[str] = None,
        glossary_tables: Optional[List[str]] = None,
    ) -> List[HybridSearchResult]:
        """Perform tri-hybrid search combining glossary, keyword, and vector search.

        우선순위: Glossary (도메인 지식) > Keyword (정확한 매칭) > Vector (의미적 유사도)

        Args:
            query: User query string
            glossary_weight: Weight for glossary match (0-1), default 0.4 (highest priority)
            keyword_weight: Weight for keyword search (0-1), default 0.3
            vector_weight: Weight for vector search (0-1), default 0.3
            top_k: Number of results to return
            target_id: Target database ID for target-specific vector search
            glossary_tables: List of table names from glossary_pre_search_node

        Returns:
            List of HybridSearchResult sorted by combined score
        """
        from app.services.vector_store import VectorStoreService
        from app.services.target_database_service import get_target_database_service

        # Get target_name from target_id for vector store collection
        target_service = get_target_database_service()
        if target_id:
            target = await target_service.get_target(target_id)
        else:
            target = await target_service.get_default_target()
        target_name = target.name if target else None

        # Normalize weights
        total_weight = glossary_weight + keyword_weight + vector_weight
        glossary_weight = glossary_weight / total_weight
        keyword_weight = keyword_weight / total_weight
        vector_weight = vector_weight / total_weight

        # Glossary tables set (for fast lookup)
        glossary_table_set = set(glossary_tables or [])

        # Perform keyword search
        keyword_results = await self.keyword_search(query)
        keyword_by_table = {r["table_name"]: r for r in keyword_results}

        # Perform vector search with target-specific collection
        vector_service = VectorStoreService(target_name=target_name)
        vector_results = await vector_service.search(query, top_k=top_k * 2)
        vector_by_table = {r["table_name"]: r for r in vector_results}

        # ========================================================================
        # Glossary 테이블 스키마 조회 (벡터 검색에 없으면 별도 조회)
        # ========================================================================
        # glossary_tables 중 vector 결과에 없는 테이블의 스키마를 조회
        missing_glossary_tables = [t for t in glossary_table_set if t not in vector_by_table]
        if missing_glossary_tables:
            glossary_schema_results = await vector_service.get_tables_by_names(missing_glossary_tables)
            for schema_result in glossary_schema_results:
                table_name = schema_result.get("table_name")
                if table_name:
                    vector_by_table[table_name] = schema_result
            print(f"[HYBRID-SEARCH] Retrieved schema for {len(glossary_schema_results)} glossary-only tables: {missing_glossary_tables}")

        # ========================================================================
        # Tri-Hybrid: Combine glossary + keyword + vector results
        # ========================================================================
        # 모든 후보 테이블 수집 (glossary, keyword, vector 결과 합집합)
        all_tables = set(keyword_by_table.keys()) | set(vector_by_table.keys()) | glossary_table_set
        combined_results = []

        for table in all_tables:
            keyword_data = keyword_by_table.get(table, {})
            vector_data = vector_by_table.get(table, {})

            # Glossary 점수: glossary_tables에 포함되면 1.0, 아니면 0.0
            glossary_score = 1.0 if table in glossary_table_set else 0.0
            keyword_score = keyword_data.get("keyword_score", 0)
            vector_score = vector_data.get("similarity", 0)

            # Tri-Hybrid 점수 계산
            combined_score = (
                (glossary_score * glossary_weight) +
                (keyword_score * keyword_weight) +
                (vector_score * vector_weight)
            )

            combined_results.append(
                HybridSearchResult(
                    table_name=table,
                    combined_score=combined_score,
                    glossary_score=glossary_score,
                    keyword_score=keyword_score,
                    vector_score=vector_score,
                    matched_keywords=keyword_data.get("matched_keywords", []),
                    content=vector_data.get("content"),
                    is_glossary_match=table in glossary_table_set,
                )
            )

        # Sort by combined score and return top_k
        combined_results.sort(key=lambda x: x.combined_score, reverse=True)
        return combined_results[:top_k]


# Global service instance
_keyword_mapping_service: Optional[KeywordMappingService] = None


def get_keyword_mapping_service(target_id: Optional[str] = None) -> KeywordMappingService:
    """Get a keyword mapping service instance.

    Args:
        target_id: Target database ID. If None, returns global instance for backwards compatibility.

    Returns:
        KeywordMappingService instance
    """
    if target_id:
        # Return a new instance with specific target_id
        return KeywordMappingService(target_id=target_id)

    # Backwards compatibility: return global instance
    global _keyword_mapping_service
    if _keyword_mapping_service is None:
        _keyword_mapping_service = KeywordMappingService()
    return _keyword_mapping_service
