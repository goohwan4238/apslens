"""Prompt management service with CRUD operations and caching.

Supports target-specific prompts with fallback to global prompts:
1. Target-specific prompt (target_id = <uuid>)
2. Global prompt (target_id = NULL)
3. Default prompt (from default_prompts.py)
"""

import time
from typing import Any, Dict, List, Optional
from uuid import UUID as PyUUID

from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db_models import PromptModel, PromptHistoryModel
from app.models.prompt import (
    PromptCreate,
    PromptUpdate,
    PromptResponse,
    PromptHistoryResponse,
)
from app.services.database import get_session
from app.services.default_prompts import get_default_prompt, get_all_default_prompts


class PromptCache:
    """In-memory cache for prompts with TTL."""

    def __init__(self, ttl_seconds: int = 300):  # 5 minutes default
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._timestamps: Dict[str, float] = {}
        self._ttl = ttl_seconds

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        """Get cached prompt if not expired."""
        if key not in self._cache:
            return None
        if time.time() - self._timestamps.get(key, 0) > self._ttl:
            self.invalidate(key)
            return None
        return self._cache[key]

    def set(self, key: str, value: Dict[str, Any]) -> None:
        """Cache a prompt."""
        self._cache[key] = value
        self._timestamps[key] = time.time()

    def invalidate(self, key: str) -> None:
        """Invalidate a cached prompt."""
        self._cache.pop(key, None)
        self._timestamps.pop(key, None)

    def invalidate_all(self) -> None:
        """Clear all cached prompts."""
        self._cache.clear()
        self._timestamps.clear()


# Global cache instance
_prompt_cache = PromptCache()


class PromptService:
    """Service for managing prompts with database persistence and caching.

    Supports target-specific prompts with fallback to global prompts.
    """

    def __init__(self, target_id: Optional[str] = None):
        self._initialized = False
        self.target_id = target_id

    async def initialize_default_prompts(self) -> None:
        """Initialize database with default prompts if not exists."""
        if self._initialized:
            return

        async with await get_session() as session:
            # Check if prompts table has any data
            result = await session.execute(select(func.count()).select_from(PromptModel))
            count = result.scalar()

            if count == 0:
                # Insert default prompts
                default_prompts = get_all_default_prompts()
                for key, data in default_prompts.items():
                    prompt = PromptModel(
                        key=key,
                        name=data["name"],
                        description=data.get("description"),
                        content=data["content"],
                        temperature=data.get("temperature", 0.0),
                        is_active=True,
                        metadata_=data.get("metadata", {}),
                    )
                    session.add(prompt)

                await session.commit()
                print(f"Initialized {len(default_prompts)} default prompts")

        self._initialized = True

    async def get_prompt(self, key: str, use_cache: bool = True) -> Optional[PromptResponse]:
        """Get a prompt by key with target-specific fallback.

        Lookup order:
        1. Target-specific prompt (if target_id is set)
        2. Global prompt (target_id IS NULL)
        3. Default prompt from default_prompts.py

        Args:
            key: Prompt key
            use_cache: Whether to use cache (default True)

        Returns:
            PromptResponse or None if not found
        """
        # Build cache key including target_id
        cache_key = f"{key}:{self.target_id or 'global'}"

        # Check cache first
        if use_cache:
            cached = _prompt_cache.get(cache_key)
            if cached:
                return PromptResponse(**cached)

        async with await get_session() as session:
            prompt = None

            # 1. First try target-specific prompt
            if self.target_id:
                target_uuid = PyUUID(self.target_id)
                result = await session.execute(
                    select(PromptModel).where(
                        PromptModel.key == key,
                        PromptModel.target_id == target_uuid,
                        PromptModel.is_active == True
                    )
                )
                prompt = result.scalar_one_or_none()

            # 2. Fallback to global prompt (target_id IS NULL)
            if not prompt:
                result = await session.execute(
                    select(PromptModel).where(
                        PromptModel.key == key,
                        PromptModel.target_id.is_(None),
                        PromptModel.is_active == True
                    )
                )
                prompt = result.scalar_one_or_none()

            if prompt:
                # Get current version
                version_result = await session.execute(
                    select(func.max(PromptHistoryModel.version))
                    .where(PromptHistoryModel.prompt_id == prompt.id)
                )
                current_version = version_result.scalar() or 1

                response_data = {
                    **prompt.to_dict(),
                    "current_version": current_version,
                }

                # Cache it
                if use_cache:
                    _prompt_cache.set(cache_key, response_data)

                return PromptResponse(**response_data)

        # 3. Final fallback to default prompt
        try:
            default = get_default_prompt(key)
            return PromptResponse(
                id="default",
                target_id=None,
                key=key,
                name=default["name"],
                description=default.get("description"),
                content=default["content"],
                temperature=default.get("temperature", 0.0),
                is_active=True,
                metadata=default.get("metadata", {}),
                current_version=0,
            )
        except KeyError:
            return None

    async def get_prompt_content(self, key: str) -> str:
        """Get prompt content by key (for use in nodes.py).

        Args:
            key: Prompt key

        Returns:
            Prompt content string
        """
        prompt = await self.get_prompt(key)
        if prompt:
            return prompt.content
        raise KeyError(f"Prompt not found: {key}")

    async def get_prompt_with_temperature(self, key: str) -> tuple[str, float]:
        """Get prompt content and temperature by key.

        Args:
            key: Prompt key

        Returns:
            Tuple of (content, temperature)
        """
        prompt = await self.get_prompt(key)
        if prompt:
            return prompt.content, prompt.temperature
        raise KeyError(f"Prompt not found: {key}")

    async def list_prompts(self, include_inactive: bool = False) -> List[PromptResponse]:
        """List prompts with target-specific preference.

        Returns one prompt per key:
        - If target_id is set: prefer target-specific, fallback to global
        - If no target_id: return global only

        Args:
            include_inactive: Whether to include inactive prompts

        Returns:
            List of PromptResponse (one per key)
        """
        async with await get_session() as session:
            # First, check if target_id column exists in the database
            has_target_id = await self._check_target_id_column(session)

            # Build base query conditions
            active_filter = True if include_inactive else PromptModel.is_active == True

            # 1. Get all global prompts first
            global_query = select(PromptModel).where(
                PromptModel.target_id.is_(None) if has_target_id else True,
                active_filter
            )
            global_result = await session.execute(global_query)
            global_prompts = {p.key: p for p in global_result.scalars().all()}

            # 2. If target_id is set, get target-specific prompts and override
            if has_target_id and self.target_id:
                target_uuid = PyUUID(self.target_id)
                target_query = select(PromptModel).where(
                    PromptModel.target_id == target_uuid,
                    active_filter
                )
                target_result = await session.execute(target_query)

                # Override global with target-specific
                for p in target_result.scalars().all():
                    global_prompts[p.key] = p

            # 3. Build response list (one per key, sorted)
            responses = []
            for key in sorted(global_prompts.keys()):
                prompt = global_prompts[key]
                # Get current version for this prompt
                version_result = await session.execute(
                    select(func.max(PromptHistoryModel.version))
                    .where(PromptHistoryModel.prompt_id == prompt.id)
                )
                current_version = version_result.scalar() or 1

                responses.append(PromptResponse(
                    **prompt.to_dict(),
                    current_version=current_version,
                ))

            return responses

    async def _check_target_id_column(self, session) -> bool:
        """Check if target_id column exists in prompts table."""
        try:
            from sqlalchemy import text
            result = await session.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'prompts' AND column_name = 'target_id'")
            )
            return result.scalar() is not None
        except Exception:
            return False

    async def update_prompt(
        self,
        key: str,
        update: PromptUpdate,
    ) -> Optional[PromptResponse]:
        """Update a prompt and create history entry.

        Updates target-specific prompt if target_id is set, otherwise global prompt.
        If target_id is set but no target-specific prompt exists, creates one by
        copying from the global prompt.

        Args:
            key: Prompt key
            update: Update data

        Returns:
            Updated PromptResponse or None if not found
        """
        async with await get_session() as session:
            prompt = None

            # Build query with target_id filter
            if self.target_id:
                target_uuid = PyUUID(self.target_id)
                result = await session.execute(
                    select(PromptModel).where(
                        PromptModel.key == key,
                        PromptModel.target_id == target_uuid
                    )
                )
                prompt = result.scalar_one_or_none()

                # If target-specific prompt doesn't exist, create one from global
                if not prompt:
                    # Find global prompt to copy from
                    global_result = await session.execute(
                        select(PromptModel).where(
                            PromptModel.key == key,
                            PromptModel.target_id.is_(None)
                        )
                    )
                    global_prompt = global_result.scalar_one_or_none()

                    if not global_prompt:
                        return None  # No global prompt to copy from

                    # Create target-specific prompt by copying global
                    prompt = PromptModel(
                        target_id=target_uuid,
                        key=key,
                        name=f"{global_prompt.name} ({self.target_id[:8]}...)",
                        description=global_prompt.description,
                        content=global_prompt.content,
                        temperature=global_prompt.temperature,
                        is_active=True,
                        metadata_={**global_prompt.metadata_, "copied_from_global": True},
                    )
                    session.add(prompt)
                    await session.flush()  # Get the ID

                    # Create initial history entry for the new target-specific prompt
                    initial_history = PromptHistoryModel(
                        prompt_id=prompt.id,
                        version=1,
                        content=prompt.content,
                        temperature=prompt.temperature,
                        metadata_=prompt.metadata_,
                        change_reason="Created target-specific prompt from global",
                    )
                    session.add(initial_history)
            else:
                result = await session.execute(
                    select(PromptModel).where(
                        PromptModel.key == key,
                        PromptModel.target_id.is_(None)
                    )
                )
                prompt = result.scalar_one_or_none()

            if not prompt:
                return None

            # Get current version
            version_result = await session.execute(
                select(func.max(PromptHistoryModel.version))
                .where(PromptHistoryModel.prompt_id == prompt.id)
            )
            current_version = version_result.scalar() or 0
            new_version = current_version + 1

            # Create history entry before update
            history = PromptHistoryModel(
                prompt_id=prompt.id,
                version=new_version,
                content=update.content if update.content else prompt.content,
                temperature=update.temperature if update.temperature is not None else prompt.temperature,
                metadata_=update.metadata if update.metadata else prompt.metadata_,
                change_reason=update.change_reason,
                changed_by=update.changed_by,
            )
            session.add(history)

            # Update prompt
            if update.name is not None:
                prompt.name = update.name
            if update.description is not None:
                prompt.description = update.description
            if update.content is not None:
                prompt.content = update.content
            if update.temperature is not None:
                prompt.temperature = update.temperature
            if update.metadata is not None:
                prompt.metadata_ = update.metadata

            await session.commit()
            await session.refresh(prompt)

            # Invalidate cache
            _prompt_cache.invalidate(key)

            return PromptResponse(
                **prompt.to_dict(),
                current_version=new_version,
            )

    async def get_prompt_history(
        self,
        key: str,
        limit: int = 50,
    ) -> List[PromptHistoryResponse]:
        """Get version history for a prompt.

        Args:
            key: Prompt key
            limit: Maximum number of history entries

        Returns:
            List of PromptHistoryResponse
        """
        async with await get_session() as session:
            # Get prompt with target_id filter to avoid MultipleResultsFound
            if self.target_id:
                target_uuid = PyUUID(self.target_id)
                prompt_result = await session.execute(
                    select(PromptModel).where(
                        PromptModel.key == key,
                        PromptModel.target_id == target_uuid
                    )
                )
            else:
                prompt_result = await session.execute(
                    select(PromptModel).where(
                        PromptModel.key == key,
                        PromptModel.target_id.is_(None)
                    )
                )
            prompt = prompt_result.scalar_one_or_none()

            if not prompt:
                return []

            # Get history
            result = await session.execute(
                select(PromptHistoryModel)
                .where(PromptHistoryModel.prompt_id == prompt.id)
                .order_by(desc(PromptHistoryModel.version))
                .limit(limit)
            )
            history = result.scalars().all()

            return [
                PromptHistoryResponse(**h.to_dict())
                for h in history
            ]

    async def rollback_prompt(
        self,
        key: str,
        version: int,
        change_reason: Optional[str] = None,
        changed_by: Optional[str] = None,
    ) -> Optional[PromptResponse]:
        """Rollback a prompt to a specific version.

        Args:
            key: Prompt key
            version: Version to rollback to
            change_reason: Reason for rollback
            changed_by: Who made the rollback

        Returns:
            Updated PromptResponse or None if not found
        """
        async with await get_session() as session:
            # Get prompt
            prompt_result = await session.execute(
                select(PromptModel).where(PromptModel.key == key)
            )
            prompt = prompt_result.scalar_one_or_none()

            if not prompt:
                return None

            # Get target version from history
            history_result = await session.execute(
                select(PromptHistoryModel)
                .where(
                    PromptHistoryModel.prompt_id == prompt.id,
                    PromptHistoryModel.version == version,
                )
            )
            target_history = history_result.scalar_one_or_none()

            if not target_history:
                return None

            # Create update from historical version
            update = PromptUpdate(
                content=target_history.content,
                temperature=target_history.temperature,
                metadata=target_history.metadata_,
                change_reason=change_reason or f"Rollback to version {version}",
                changed_by=changed_by,
            )

            return await self.update_prompt(key, update)

    async def create_prompt(self, create: PromptCreate) -> PromptResponse:
        """Create a new prompt.

        Args:
            create: Prompt creation data

        Returns:
            Created PromptResponse
        """
        async with await get_session() as session:
            prompt = PromptModel(
                key=create.key,
                name=create.name,
                description=create.description,
                content=create.content,
                temperature=create.temperature,
                metadata_=create.metadata or {},
            )
            session.add(prompt)
            await session.commit()
            await session.refresh(prompt)

            # Create initial history entry
            history = PromptHistoryModel(
                prompt_id=prompt.id,
                version=1,
                content=prompt.content,
                temperature=prompt.temperature,
                metadata_=prompt.metadata_,
                change_reason="Initial creation",
            )
            session.add(history)
            await session.commit()

            return PromptResponse(
                **prompt.to_dict(),
                current_version=1,
            )


# Global service instance (for backwards compatibility without target_id)
_prompt_service: Optional[PromptService] = None


def get_prompt_service(target_id: Optional[str] = None) -> PromptService:
    """Get a prompt service instance with optional target_id.

    Args:
        target_id: Target database ID. If provided, returns a new instance
                   for target-specific prompt lookup. If None, returns global instance.

    Returns:
        PromptService instance
    """
    if target_id:
        # Return a new instance with specific target_id for target-specific prompts
        return PromptService(target_id=target_id)

    # Backwards compatibility: return global instance for global prompts
    global _prompt_service
    if _prompt_service is None:
        _prompt_service = PromptService()
    return _prompt_service
