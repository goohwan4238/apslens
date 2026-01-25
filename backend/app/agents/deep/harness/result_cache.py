"""Thread-local Result Cache for Deep Agent V4.

SubAgent 도구(sql_query, visualize)의 결과를 스레드별로 캐싱합니다.
이를 통해 main agent의 이벤트 스트림에 포함되지 않는 SubAgent 도구 결과를
complete 이벤트에 포함할 수 있습니다.

Usage:
    # API에서 컨텍스트 설정
    set_current_thread_id(thread_id)

    # 도구에서 결과 저장 (thread_id 자동 감지)
    cache = get_current_cache()
    cache.set_sql_result(result)

    # API에서 결과 조회
    cache = get_result_cache(thread_id)
    sql_result = cache.get_sql_result()
"""

import logging
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import threading

logger = logging.getLogger(__name__)


# =============================================================================
# Context Variable for Current Thread ID
# =============================================================================

_current_thread_id: ContextVar[Optional[str]] = ContextVar("current_thread_id", default=None)


def set_current_thread_id(thread_id: str) -> None:
    """Set current thread ID in async context.

    Call this in the API before invoking the agent.

    Args:
        thread_id: Thread ID for current request
    """
    _current_thread_id.set(thread_id)
    logger.debug(f"[ResultCache] Context set: thread_id={thread_id}")


def get_current_thread_id() -> Optional[str]:
    """Get current thread ID from async context.

    Returns:
        Current thread ID or None
    """
    return _current_thread_id.get()


def get_current_cache() -> Optional["ThreadResultCache"]:
    """Get result cache for current async context.

    Returns:
        ThreadResultCache for current thread or None if not set
    """
    thread_id = get_current_thread_id()
    if thread_id:
        return get_result_cache(thread_id)
    return None


# =============================================================================
# Result Cache Data Class
# =============================================================================

@dataclass
class ThreadResultCache:
    """Thread-specific result cache."""

    thread_id: str
    sql_result: Optional[Dict[str, Any]] = None
    viz_result: Optional[Dict[str, Any]] = None
    python_result: Optional[Dict[str, Any]] = None
    domain_context: Optional[str] = None

    # Additional metadata
    sql_execution_count: int = 0
    viz_execution_count: int = 0
    python_execution_count: int = 0

    def set_sql_result(self, result: Dict[str, Any]) -> None:
        """Store SQL query result."""
        self.sql_result = result
        self.sql_execution_count += 1
        logger.debug(f"[ResultCache:{self.thread_id}] SQL result cached (count={self.sql_execution_count})")

    def get_sql_result(self) -> Optional[Dict[str, Any]]:
        """Retrieve SQL query result."""
        return self.sql_result

    def set_viz_result(self, result: Dict[str, Any]) -> None:
        """Store visualization result."""
        self.viz_result = result
        self.viz_execution_count += 1
        logger.debug(f"[ResultCache:{self.thread_id}] Viz result cached (count={self.viz_execution_count})")

    def get_viz_result(self) -> Optional[Dict[str, Any]]:
        """Retrieve visualization result."""
        return self.viz_result

    def set_python_result(self, result: Dict[str, Any]) -> None:
        """Store Python analysis result."""
        self.python_result = result
        self.python_execution_count += 1
        logger.debug(f"[ResultCache:{self.thread_id}] Python result cached (count={self.python_execution_count})")

    def get_python_result(self) -> Optional[Dict[str, Any]]:
        """Retrieve Python analysis result."""
        return self.python_result

    def set_domain_context(self, context: str) -> None:
        """Store domain context from search_glossary."""
        self.domain_context = context

    def get_domain_context(self) -> Optional[str]:
        """Retrieve domain context."""
        return self.domain_context

    def clear(self) -> None:
        """Clear all cached results."""
        self.sql_result = None
        self.viz_result = None
        self.python_result = None
        self.domain_context = None
        logger.debug(f"[ResultCache:{self.thread_id}] Cache cleared")


# =============================================================================
# Global Cache Registry
# =============================================================================

_cache_lock = threading.Lock()
_cache_registry: Dict[str, ThreadResultCache] = {}


def get_result_cache(thread_id: str) -> ThreadResultCache:
    """Get or create result cache for thread.

    Args:
        thread_id: Thread ID to get cache for

    Returns:
        ThreadResultCache instance
    """
    with _cache_lock:
        if thread_id not in _cache_registry:
            _cache_registry[thread_id] = ThreadResultCache(thread_id=thread_id)
            logger.debug(f"[ResultCache] Created cache for thread: {thread_id}")
        return _cache_registry[thread_id]


def delete_result_cache(thread_id: str) -> bool:
    """Delete result cache for thread.

    Args:
        thread_id: Thread ID to delete cache for

    Returns:
        True if cache was deleted, False if not found
    """
    with _cache_lock:
        if thread_id in _cache_registry:
            del _cache_registry[thread_id]
            logger.debug(f"[ResultCache] Deleted cache for thread: {thread_id}")
            return True
        return False


def get_all_cache_thread_ids() -> List[str]:
    """Get all thread IDs with active caches.

    Returns:
        List of thread IDs
    """
    with _cache_lock:
        return list(_cache_registry.keys())


def clear_all_caches() -> int:
    """Clear all result caches.

    Returns:
        Number of caches cleared
    """
    with _cache_lock:
        count = len(_cache_registry)
        _cache_registry.clear()
        logger.info(f"[ResultCache] Cleared all {count} caches")
        return count


# =============================================================================
# Export
# =============================================================================

__all__ = [
    "ThreadResultCache",
    "get_result_cache",
    "delete_result_cache",
    "get_all_cache_thread_ids",
    "clear_all_caches",
    # Context helpers
    "set_current_thread_id",
    "get_current_thread_id",
    "get_current_cache",
]
