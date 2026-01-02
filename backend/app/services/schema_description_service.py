"""Schema description service with CRUD operations and caching."""

import time
from typing import Any, Dict, List, Optional, Tuple

from uuid import UUID as PyUUID

from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db_models import SchemaDescriptionModel
from app.models.schema_description import (
    SchemaDescriptionCreate,
    SchemaDescriptionUpdate,
    SchemaDescriptionResponse,
    TableDescriptionsResponse,
)
from app.services.database import get_session


class SchemaDescriptionCache:
    """In-memory cache for schema descriptions.

    Structure: table_name -> column_name (or "__table__" for table-level) -> description data
    """

    # Special key for table-level descriptions
    TABLE_LEVEL_KEY = "__table__"

    def __init__(self, ttl_seconds: int = 300):  # 5 minutes default
        self._descriptions: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._timestamps: Dict[str, float] = {}
        self._ttl = ttl_seconds
        self._last_full_refresh: float = 0

    def get_table_description(self, table_name: str) -> Optional[Dict[str, Any]]:
        """Get table-level description if not expired."""
        return self._get(table_name, self.TABLE_LEVEL_KEY)

    def get_column_description(
        self, table_name: str, column_name: str
    ) -> Optional[Dict[str, Any]]:
        """Get column description if not expired."""
        return self._get(table_name, column_name)

    def _get(
        self, table_name: str, column_key: str
    ) -> Optional[Dict[str, Any]]:
        """Internal get method."""
        if table_name not in self._descriptions:
            return None
        if column_key not in self._descriptions[table_name]:
            return None

        cache_key = f"{table_name}:{column_key}"
        if time.time() - self._timestamps.get(cache_key, 0) > self._ttl:
            self._invalidate(table_name, column_key)
            return None

        return self._descriptions[table_name][column_key]

    def set(
        self,
        table_name: str,
        column_name: Optional[str],
        value: Dict[str, Any],
    ) -> None:
        """Cache a description."""
        column_key = column_name if column_name else self.TABLE_LEVEL_KEY

        if table_name not in self._descriptions:
            self._descriptions[table_name] = {}

        self._descriptions[table_name][column_key] = value
        self._timestamps[f"{table_name}:{column_key}"] = time.time()

    def invalidate(
        self, table_name: str, column_name: Optional[str] = None
    ) -> None:
        """Invalidate a cached description."""
        if column_name is None:
            # Invalidate table-level description
            self._invalidate(table_name, self.TABLE_LEVEL_KEY)
        else:
            self._invalidate(table_name, column_name)

    def _invalidate(self, table_name: str, column_key: str) -> None:
        """Internal invalidate method."""
        if table_name in self._descriptions:
            self._descriptions[table_name].pop(column_key, None)
            if not self._descriptions[table_name]:
                del self._descriptions[table_name]
        self._timestamps.pop(f"{table_name}:{column_key}", None)

    def invalidate_all(self) -> None:
        """Clear all cached descriptions."""
        self._descriptions.clear()
        self._timestamps.clear()
        self._last_full_refresh = 0

    def needs_refresh(self) -> bool:
        """Check if full cache refresh is needed."""
        return time.time() - self._last_full_refresh > self._ttl

    def mark_refreshed(self) -> None:
        """Mark that full cache has been refreshed."""
        self._last_full_refresh = time.time()

    def get_all_for_table(self, table_name: str) -> Dict[str, Dict[str, Any]]:
        """Get all descriptions for a table (table + columns)."""
        if table_name not in self._descriptions:
            return {}
        return self._descriptions[table_name].copy()

    def get_all(self) -> Dict[str, Dict[str, Dict[str, Any]]]:
        """Get all cached descriptions."""
        return self._descriptions.copy()


# Global cache instance
_schema_desc_cache = SchemaDescriptionCache()


class SchemaDescriptionService:
    """Service for managing schema descriptions with database persistence and caching."""

    def __init__(self, target_id: Optional[str] = None):
        self._initialized = False
        self.target_id = target_id

    async def ensure_cache_loaded(self) -> None:
        """Ensure cache is loaded with all descriptions."""
        global _schema_desc_cache

        if not _schema_desc_cache.needs_refresh():
            return

        try:
            async with await get_session() as session:
                result = await session.execute(select(SchemaDescriptionModel))
                descriptions = result.scalars().all()

                _schema_desc_cache.invalidate_all()
                for desc in descriptions:
                    _schema_desc_cache.set(
                        desc.table_name,
                        desc.column_name,
                        desc.to_dict(),
                    )

                _schema_desc_cache.mark_refreshed()
                print(f"SchemaDescriptionCache loaded: {len(descriptions)} descriptions")
        except Exception as e:
            print(f"Failed to load schema descriptions cache: {e}")
            # Don't fail - cache will be loaded on next attempt
            pass

    async def get_description(
        self,
        table_name: str,
        column_name: Optional[str] = None,
        use_cache: bool = True,
    ) -> Optional[SchemaDescriptionResponse]:
        """Get a schema description.

        Args:
            table_name: Table name
            column_name: Column name (None for table-level description)
            use_cache: Whether to use cache (default True)

        Returns:
            SchemaDescriptionResponse or None if not found
        """
        # Check cache first
        if use_cache:
            if column_name:
                cached = _schema_desc_cache.get_column_description(
                    table_name, column_name
                )
            else:
                cached = _schema_desc_cache.get_table_description(table_name)

            if cached:
                return SchemaDescriptionResponse(**cached)

        async with await get_session() as session:
            if column_name:
                query = select(SchemaDescriptionModel).where(
                    and_(
                        SchemaDescriptionModel.table_name == table_name,
                        SchemaDescriptionModel.column_name == column_name,
                    )
                )
            else:
                query = select(SchemaDescriptionModel).where(
                    and_(
                        SchemaDescriptionModel.table_name == table_name,
                        SchemaDescriptionModel.column_name.is_(None),
                    )
                )

            result = await session.execute(query)
            desc = result.scalar_one_or_none()

            if desc:
                response_data = desc.to_dict()

                # Cache it
                if use_cache:
                    _schema_desc_cache.set(table_name, column_name, response_data)

                return SchemaDescriptionResponse(**response_data)

        return None

    async def get_table_descriptions(
        self, table_name: str
    ) -> TableDescriptionsResponse:
        """Get all descriptions for a table (table + columns).

        Args:
            table_name: Table name

        Returns:
            TableDescriptionsResponse with table and column descriptions
        """
        async with await get_session() as session:
            result = await session.execute(
                select(SchemaDescriptionModel).where(
                    SchemaDescriptionModel.table_name == table_name
                )
            )
            descriptions = result.scalars().all()

            table_desc = None
            column_descs = []

            for desc in descriptions:
                response = SchemaDescriptionResponse(**desc.to_dict())
                if desc.column_name is None:
                    table_desc = response
                else:
                    column_descs.append(response)

            return TableDescriptionsResponse(
                table_name=table_name,
                table_description=table_desc,
                column_descriptions=column_descs,
            )

    async def list_descriptions(self) -> List[SchemaDescriptionResponse]:
        """List all schema descriptions.

        Returns:
            List of SchemaDescriptionResponse
        """
        async with await get_session() as session:
            query = select(SchemaDescriptionModel).order_by(
                SchemaDescriptionModel.table_name,
                SchemaDescriptionModel.column_name,
            )
            # Filter by target_id if specified (include legacy data without target_id)
            if self.target_id:
                target_uuid = PyUUID(self.target_id)
                query = query.where(
                    or_(
                        SchemaDescriptionModel.target_id == target_uuid,
                        SchemaDescriptionModel.target_id.is_(None),  # Include legacy data
                    )
                )

            result = await session.execute(query)
            descriptions = result.scalars().all()

            return [SchemaDescriptionResponse(**d.to_dict()) for d in descriptions]

    async def save_description(
        self,
        table_name: str,
        column_name: Optional[str],
        description: str,
        keywords: Optional[List[str]] = None,
    ) -> SchemaDescriptionResponse:
        """Save (create or update) a schema description.

        Args:
            table_name: Table name
            column_name: Column name (None for table-level)
            description: Description text
            keywords: List of search keywords

        Returns:
            SchemaDescriptionResponse
        """
        async with await get_session() as session:
            # Check if exists
            if column_name:
                query = select(SchemaDescriptionModel).where(
                    and_(
                        SchemaDescriptionModel.table_name == table_name,
                        SchemaDescriptionModel.column_name == column_name,
                    )
                )
            else:
                query = select(SchemaDescriptionModel).where(
                    and_(
                        SchemaDescriptionModel.table_name == table_name,
                        SchemaDescriptionModel.column_name.is_(None),
                    )
                )

            result = await session.execute(query)
            existing = result.scalar_one_or_none()

            if existing:
                # Update
                existing.description = description
                existing.keywords = keywords or []
                await session.commit()
                await session.refresh(existing)
                desc_model = existing
            else:
                # Create
                desc_model = SchemaDescriptionModel(
                    table_name=table_name,
                    column_name=column_name,
                    description=description,
                    keywords=keywords or [],
                    target_id=self.target_id,
                )
                session.add(desc_model)
                await session.commit()
                await session.refresh(desc_model)

            response_data = desc_model.to_dict()

            # Update cache
            _schema_desc_cache.set(table_name, column_name, response_data)

            return SchemaDescriptionResponse(**response_data)

    async def delete_description(
        self,
        table_name: str,
        column_name: Optional[str] = None,
    ) -> bool:
        """Delete a schema description.

        Args:
            table_name: Table name
            column_name: Column name (None for table-level)

        Returns:
            True if deleted, False if not found
        """
        async with await get_session() as session:
            if column_name:
                query = select(SchemaDescriptionModel).where(
                    and_(
                        SchemaDescriptionModel.table_name == table_name,
                        SchemaDescriptionModel.column_name == column_name,
                    )
                )
            else:
                query = select(SchemaDescriptionModel).where(
                    and_(
                        SchemaDescriptionModel.table_name == table_name,
                        SchemaDescriptionModel.column_name.is_(None),
                    )
                )

            result = await session.execute(query)
            desc = result.scalar_one_or_none()

            if not desc:
                return False

            await session.delete(desc)
            await session.commit()

            # Invalidate cache
            _schema_desc_cache.invalidate(table_name, column_name)

            return True

    async def get_descriptions_for_vectorization(
        self,
    ) -> Dict[str, Tuple[Optional[str], List[str], List[Tuple[str, str, List[str]]]]]:
        """Get all descriptions organized for vectorization.

        Returns:
            Dict mapping table_name to:
            - table description (or None)
            - table keywords
            - list of (column_name, description, keywords) tuples
        """
        async with await get_session() as session:
            query = select(SchemaDescriptionModel)
            # Filter by target_id if specified (include legacy data without target_id)
            if self.target_id:
                target_uuid = PyUUID(self.target_id)
                query = query.where(
                    or_(
                        SchemaDescriptionModel.target_id == target_uuid,
                        SchemaDescriptionModel.target_id.is_(None),  # Include legacy data
                    )
                )

            result = await session.execute(query)
            descriptions = result.scalars().all()

            organized: Dict[str, Tuple[Optional[str], List[str], List[Tuple[str, str, List[str]]]]] = {}

            for desc in descriptions:
                if desc.table_name not in organized:
                    organized[desc.table_name] = (None, [], [])

                table_desc, table_keywords, columns = organized[desc.table_name]

                if desc.column_name is None:
                    # Table-level description
                    organized[desc.table_name] = (
                        desc.description,
                        desc.keywords or [],
                        columns,
                    )
                else:
                    # Column description
                    columns.append((
                        desc.column_name,
                        desc.description,
                        desc.keywords or [],
                    ))
                    organized[desc.table_name] = (table_desc, table_keywords, columns)

            return organized


# Global service instance (for backwards compatibility without target_id)
_schema_description_service: Optional[SchemaDescriptionService] = None


def get_schema_description_service(target_id: Optional[str] = None) -> SchemaDescriptionService:
    """Get a schema description service instance.

    Args:
        target_id: Target database ID. If None, returns global instance for backwards compatibility.

    Returns:
        SchemaDescriptionService instance
    """
    if target_id:
        # Return a new instance with specific target_id
        return SchemaDescriptionService(target_id=target_id)

    # Backwards compatibility: return global instance
    global _schema_description_service
    if _schema_description_service is None:
        _schema_description_service = SchemaDescriptionService()
    return _schema_description_service
