"""Target database service with CRUD operations and connection management."""

import time
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select, update, and_, func
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.models.db_models import (
    TargetDatabaseModel,
    SchemaDescriptionModel,
    FKRelationshipModel,
    KeywordMappingModel,
    QueryHistoryModel,
)
from app.models.target import (
    TargetDatabaseCreate,
    TargetDatabaseUpdate,
    TargetDatabaseResponse,
    TargetConnectionTestResponse,
    TargetStatsResponse,
)
from app.services.database import get_session


class TargetConnectionPool:
    """Manages connection pools for multiple target databases."""

    def __init__(self):
        self._engines: Dict[str, Any] = {}  # target_id -> engine
        self._session_factories: Dict[str, async_sessionmaker] = {}
        self._last_used: Dict[str, float] = {}
        self._pool_ttl = 3600  # 1 hour

    def _cleanup_stale_pools(self) -> None:
        """Clean up pools that haven't been used recently."""
        current_time = time.time()
        stale_targets = [
            target_id
            for target_id, last_used in self._last_used.items()
            if current_time - last_used > self._pool_ttl
        ]
        for target_id in stale_targets:
            self._remove_pool(target_id)

    def _remove_pool(self, target_id: str) -> None:
        """Remove a connection pool."""
        if target_id in self._engines:
            # Note: Engine disposal should be done asynchronously
            # For now, just remove from dictionaries
            del self._engines[target_id]
        if target_id in self._session_factories:
            del self._session_factories[target_id]
        if target_id in self._last_used:
            del self._last_used[target_id]

    async def get_engine(
        self, target_id: str, connection_url: str, debug: bool = False
    ) -> Any:
        """Get or create an async engine for a target database."""
        self._cleanup_stale_pools()

        if target_id not in self._engines:
            self._engines[target_id] = create_async_engine(
                connection_url,
                echo=debug,
                pool_pre_ping=True,
                pool_size=3,
                max_overflow=5,
            )

        self._last_used[target_id] = time.time()
        return self._engines[target_id]

    async def get_session_factory(
        self, target_id: str, connection_url: str, debug: bool = False
    ) -> async_sessionmaker:
        """Get or create a session factory for a target database."""
        if target_id not in self._session_factories:
            engine = await self.get_engine(target_id, connection_url, debug)
            self._session_factories[target_id] = async_sessionmaker(
                engine,
                class_=AsyncSession,
                expire_on_commit=False,
            )

        self._last_used[target_id] = time.time()
        return self._session_factories[target_id]

    async def close_all(self) -> None:
        """Close all connection pools."""
        for engine in self._engines.values():
            await engine.dispose()
        self._engines.clear()
        self._session_factories.clear()
        self._last_used.clear()

    async def close_target(self, target_id: str) -> None:
        """Close connection pool for a specific target."""
        if target_id in self._engines:
            await self._engines[target_id].dispose()
        self._remove_pool(target_id)


# Global connection pool
_connection_pool = TargetConnectionPool()


class TargetDatabaseService:
    """Service for managing target databases."""

    def __init__(self):
        self._default_target_id: Optional[str] = None
        self._default_target_cache: Optional[Dict[str, Any]] = None
        self._cache_time: float = 0
        self._cache_ttl = 60  # 1 minute

    async def _get_default_target(self) -> Optional[TargetDatabaseModel]:
        """Get the default target database from DB."""
        async with await get_session() as session:
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    and_(
                        TargetDatabaseModel.is_default == True,
                        TargetDatabaseModel.is_active == True,
                    )
                )
            )
            return result.scalar_one_or_none()

    async def get_default_target(self) -> Optional[TargetDatabaseResponse]:
        """Get the default target database with caching."""
        current_time = time.time()

        # Check cache
        if (
            self._default_target_cache
            and current_time - self._cache_time < self._cache_ttl
        ):
            return TargetDatabaseResponse(**self._default_target_cache)

        target = await self._get_default_target()
        if target:
            self._default_target_cache = target.to_dict()
            self._cache_time = current_time
            return TargetDatabaseResponse(**self._default_target_cache)

        return None

    async def get_default_target_id(self) -> Optional[str]:
        """Get the default target ID."""
        target = await self.get_default_target()
        return target.id if target else None

    async def list_targets(
        self, include_inactive: bool = False
    ) -> List[TargetDatabaseResponse]:
        """List all target databases."""
        async with await get_session() as session:
            query = select(TargetDatabaseModel)
            if not include_inactive:
                query = query.where(TargetDatabaseModel.is_active == True)
            query = query.order_by(TargetDatabaseModel.display_name)

            result = await session.execute(query)
            targets = result.scalars().all()

            return [TargetDatabaseResponse(**t.to_dict()) for t in targets]

    async def get_target(self, target_id: str) -> Optional[TargetDatabaseResponse]:
        """Get a target database by ID."""
        async with await get_session() as session:
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.id == target_id
                )
            )
            target = result.scalar_one_or_none()

            if target:
                return TargetDatabaseResponse(**target.to_dict())
            return None

    async def get_target_by_name(
        self, name: str
    ) -> Optional[TargetDatabaseResponse]:
        """Get a target database by name."""
        async with await get_session() as session:
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.name == name
                )
            )
            target = result.scalar_one_or_none()

            if target:
                return TargetDatabaseResponse(**target.to_dict())
            return None

    async def create_target(
        self, data: TargetDatabaseCreate
    ) -> TargetDatabaseResponse:
        """Create a new target database."""
        async with await get_session() as session:
            # If this is set as default, unset other defaults
            if data.is_default:
                await session.execute(
                    update(TargetDatabaseModel).where(
                        TargetDatabaseModel.is_default == True
                    ).values(is_default=False)
                )

            target = TargetDatabaseModel(
                name=data.name,
                display_name=data.display_name,
                description=data.description,
                connection_url=data.connection_url,
                sync_connection_url=data.sync_connection_url,
                db_type=data.db_type,
                schema_name=data.schema_name,
                is_default=data.is_default,
                metadata_=data.metadata or {},
            )
            session.add(target)
            await session.commit()
            await session.refresh(target)

            # Invalidate default cache
            if data.is_default:
                self._invalidate_default_cache()

            return TargetDatabaseResponse(**target.to_dict())

    async def update_target(
        self, target_id: str, data: TargetDatabaseUpdate
    ) -> Optional[TargetDatabaseResponse]:
        """Update a target database."""
        async with await get_session() as session:
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.id == target_id
                )
            )
            target = result.scalar_one_or_none()

            if not target:
                return None

            # Update fields
            if data.display_name is not None:
                target.display_name = data.display_name
            if data.description is not None:
                target.description = data.description
            if data.connection_url is not None:
                target.connection_url = data.connection_url
                # Invalidate connection pool
                await _connection_pool.close_target(target_id)
            if data.sync_connection_url is not None:
                target.sync_connection_url = data.sync_connection_url
            if data.db_type is not None:
                target.db_type = data.db_type
            if data.schema_name is not None:
                target.schema_name = data.schema_name
            if data.is_active is not None:
                target.is_active = data.is_active
            if data.metadata is not None:
                target.metadata_ = data.metadata

            await session.commit()
            await session.refresh(target)

            # Invalidate default cache if this was the default
            if target.is_default:
                self._invalidate_default_cache()

            return TargetDatabaseResponse(**target.to_dict())

    async def delete_target(self, target_id: str) -> bool:
        """Delete a target database."""
        async with await get_session() as session:
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.id == target_id
                )
            )
            target = result.scalar_one_or_none()

            if not target:
                return False

            was_default = target.is_default

            # Close connection pool
            await _connection_pool.close_target(target_id)

            await session.delete(target)
            await session.commit()

            if was_default:
                self._invalidate_default_cache()

            return True

    async def set_default(self, target_id: str) -> bool:
        """Set a target as the default."""
        async with await get_session() as session:
            # Check if target exists and is active
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    and_(
                        TargetDatabaseModel.id == target_id,
                        TargetDatabaseModel.is_active == True,
                    )
                )
            )
            target = result.scalar_one_or_none()

            if not target:
                return False

            # Unset all defaults
            await session.execute(
                update(TargetDatabaseModel).where(
                    TargetDatabaseModel.is_default == True
                ).values(is_default=False)
            )

            # Set new default
            target.is_default = True
            await session.commit()

            self._invalidate_default_cache()

            return True

    async def test_connection(
        self, target_id: str, connection_url: Optional[str] = None
    ) -> TargetConnectionTestResponse:
        """Test connection to a target database."""
        start_time = time.time()

        try:
            # Get connection URL
            if connection_url is None:
                target = await self.get_target(target_id)
                if not target:
                    return TargetConnectionTestResponse(
                        success=False,
                        message="Target not found",
                    )
                connection_url = target.connection_url

            # Create temporary engine for testing
            # Note: asyncpg uses 'timeout' instead of 'connect_timeout'
            engine = create_async_engine(
                connection_url,
                pool_pre_ping=True,
                pool_size=1,
                connect_args={"timeout": 10},
            )

            try:
                async with engine.connect() as conn:
                    # Test query
                    from sqlalchemy import text
                    result = await conn.execute(text("SELECT 1"))
                    result.fetchone()

                latency = int((time.time() - start_time) * 1000)

                return TargetConnectionTestResponse(
                    success=True,
                    message="Connection successful",
                    latency_ms=latency,
                    details={"host": connection_url.split("@")[-1].split("/")[0]},
                )
            finally:
                await engine.dispose()

        except Exception as e:
            return TargetConnectionTestResponse(
                success=False,
                message=f"Connection failed: {str(e)}",
                latency_ms=int((time.time() - start_time) * 1000),
            )

    async def get_target_stats(self, target_id: str) -> Optional[TargetStatsResponse]:
        """Get statistics for a target database."""
        async with await get_session() as session:
            # Get target info
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.id == target_id
                )
            )
            target = result.scalar_one_or_none()

            if not target:
                return None

            # Count schema descriptions
            desc_count = await session.execute(
                select(func.count(SchemaDescriptionModel.id)).where(
                    SchemaDescriptionModel.target_id == target_id
                )
            )
            schema_desc_count = desc_count.scalar() or 0

            # Count FK relationships
            fk_count = await session.execute(
                select(func.count(FKRelationshipModel.id)).where(
                    FKRelationshipModel.target_id == target_id
                )
            )
            fk_rel_count = fk_count.scalar() or 0

            # Count keyword mappings
            kw_count = await session.execute(
                select(func.count(KeywordMappingModel.id)).where(
                    KeywordMappingModel.target_id == target_id
                )
            )
            keyword_count = kw_count.scalar() or 0

            # Count query history
            qh_count = await session.execute(
                select(func.count(QueryHistoryModel.id)).where(
                    QueryHistoryModel.target_id == target_id
                )
            )
            query_count = qh_count.scalar() or 0

            # Count golden samples
            golden_count = await session.execute(
                select(func.count(QueryHistoryModel.id)).where(
                    and_(
                        QueryHistoryModel.target_id == target_id,
                        QueryHistoryModel.is_golden == True,
                    )
                )
            )
            golden_sample_count = golden_count.scalar() or 0

            return TargetStatsResponse(
                target_id=str(target.id),
                target_name=target.name,
                display_name=target.display_name,
                schema_description_count=schema_desc_count,
                fk_relationship_count=fk_rel_count,
                keyword_mapping_count=keyword_count,
                query_history_count=query_count,
                golden_sample_count=golden_sample_count,
                last_sync_at=target.metadata_.get("last_sync_at") if target.metadata_ else None,
            )

    async def get_target_session(
        self, target_id: str, debug: bool = False
    ) -> Optional[AsyncSession]:
        """Get a database session for a specific target."""
        target = await self.get_target(target_id)
        if not target:
            return None

        session_factory = await _connection_pool.get_session_factory(
            target_id, target.connection_url, debug
        )
        return session_factory()

    def _invalidate_default_cache(self) -> None:
        """Invalidate the default target cache."""
        self._default_target_cache = None
        self._cache_time = 0


# Global service instance
_target_database_service: Optional[TargetDatabaseService] = None


def get_target_database_service() -> TargetDatabaseService:
    """Get the global target database service instance."""
    global _target_database_service
    if _target_database_service is None:
        _target_database_service = TargetDatabaseService()
    return _target_database_service


async def get_connection_pool() -> TargetConnectionPool:
    """Get the global connection pool."""
    return _connection_pool
