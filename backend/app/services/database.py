"""Database connection and query execution service."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.config import get_settings


def _convert_value(value: Any) -> Any:
    """Convert database values to JSON-serializable types."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value

# Global engine and session factory for System DB (APSLens metadata)
_engine = None
_async_session_factory = None

# Global engine and session factory for Target DB (analysis queries)
# Note: This is the legacy default target. For multi-target support,
# use TargetDatabaseService.get_target_session() instead.
_target_engine = None
_target_async_session_factory = None

# Current active target ID (for multi-target support)
_current_target_id: Optional[str] = None


def set_current_target(target_id: Optional[str]) -> None:
    """Set the current active target ID for this context."""
    global _current_target_id
    _current_target_id = target_id


def get_current_target() -> Optional[str]:
    """Get the current active target ID."""
    return _current_target_id


async def init_db():
    """Initialize database connections (System DB and Target DB)."""
    global _engine, _async_session_factory
    global _target_engine, _target_async_session_factory

    settings = get_settings()

    # System DB - for APSLens metadata (prompts, query_history, etc.)
    _engine = create_async_engine(
        settings.database_url,
        echo=settings.app_debug,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )
    _async_session_factory = async_sessionmaker(
        _engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    print(f"System DB initialized: {settings.database_url.split('@')[-1]}")

    # Target DB - for schema extraction and query execution (legacy/default target)
    # In multi-target mode, this serves as the fallback when no target is specified
    target_url = settings.effective_target_db_url
    if target_url != settings.database_url:
        _target_engine = create_async_engine(
            target_url,
            echo=settings.app_debug,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
        )
        _target_async_session_factory = async_sessionmaker(
            _target_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        print(f"Target DB initialized: {target_url.split('@')[-1]}")
    else:
        # Use same engine if target is not configured separately
        _target_engine = _engine
        _target_async_session_factory = _async_session_factory
        print("Target DB: Using system DB (no separate target configured)")


async def close_db():
    """Close database connections."""
    global _engine, _target_engine
    if _engine:
        await _engine.dispose()
        print("System DB connection closed.")
    if _target_engine and _target_engine != _engine:
        await _target_engine.dispose()
        print("Target DB connection closed.")


async def get_session() -> AsyncSession:
    """Get system database session (for APSLens metadata)."""
    if _async_session_factory is None:
        await init_db()
    return _async_session_factory()


async def get_target_session() -> AsyncSession:
    """Get target database session (for schema extraction and query execution)."""
    if _target_async_session_factory is None:
        await init_db()
    return _target_async_session_factory()


async def execute_query(
    sql: str,
    params: Optional[Dict[str, Any]] = None,
    timeout: int = 30,
    use_target_db: bool = True,
) -> Dict[str, Any]:
    """
    Execute a SQL query and return results.

    Args:
        sql: SQL query string
        params: Query parameters
        timeout: Query timeout in seconds
        use_target_db: If True, use target DB; if False, use system DB

    Returns:
        Dictionary with data, columns, and row_count
    """
    settings = get_settings()
    max_rows = settings.query_max_rows

    # Use target DB for analysis queries, system DB for metadata queries
    session_getter = get_target_session if use_target_db else get_session
    async with await session_getter() as session:
        try:
            # Add LIMIT if not present for safety
            sql_upper = sql.strip().upper()
            if "LIMIT" not in sql_upper and sql_upper.startswith("SELECT"):
                sql = f"{sql.rstrip(';')} LIMIT {max_rows}"

            result = await session.execute(
                text(sql),
                params or {},
            )

            # Get column information
            if result.returns_rows:
                columns = [
                    {"name": col, "type": "unknown"}
                    for col in result.keys()
                ]
                rows = result.fetchall()
                data = [
                    {col: _convert_value(val) for col, val in zip(result.keys(), row)}
                    for row in rows
                ]
            else:
                columns = []
                data = []

            return {
                "data": data,
                "columns": columns,
                "row_count": len(data),
            }
        except Exception as e:
            await session.rollback()
            raise e


async def get_table_ddl(table_name: str, schema: str = "public") -> str:
    """
    Get DDL (CREATE TABLE statement) for a table.

    Args:
        table_name: Name of the table
        schema: Schema name (default: public)

    Returns:
        DDL string
    """
    sql = """
    SELECT
        'CREATE TABLE ' || c.table_schema || '.' || c.table_name || ' (' ||
        string_agg(
            c.column_name || ' ' || c.data_type ||
            CASE WHEN c.is_nullable = 'NO' THEN ' NOT NULL' ELSE '' END ||
            CASE WHEN c.column_default IS NOT NULL THEN ' DEFAULT ' || c.column_default ELSE '' END,
            ', '
        ) || ');' as ddl
    FROM information_schema.columns c
    WHERE c.table_name = :table_name
      AND c.table_schema = :schema
    GROUP BY c.table_schema, c.table_name
    """

    result = await execute_query(sql, {"table_name": table_name, "schema": schema})
    if result["data"]:
        return result["data"][0].get("ddl", "")
    return ""


async def execute_query_on_target(
    sql: str,
    target_id: str,
    params: Optional[Dict[str, Any]] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    """
    Execute a SQL query on a specific target database.

    Args:
        sql: SQL query string
        target_id: Target database ID
        params: Query parameters
        timeout: Query timeout in seconds

    Returns:
        Dictionary with data, columns, and row_count
    """
    # Import here to avoid circular imports
    from app.services.target_database_service import get_target_database_service

    settings = get_settings()
    max_rows = settings.query_max_rows

    service = get_target_database_service()
    session = await service.get_target_session(target_id, debug=settings.app_debug)

    if session is None:
        raise ValueError(f"Target database not found: {target_id}")

    async with session:
        try:
            # Add LIMIT if not present for safety
            sql_upper = sql.strip().upper()
            if "LIMIT" not in sql_upper and sql_upper.startswith("SELECT"):
                sql = f"{sql.rstrip(';')} LIMIT {max_rows}"

            result = await session.execute(
                text(sql),
                params or {},
            )

            # Get column information
            if result.returns_rows:
                columns = [
                    {"name": col, "type": "unknown"}
                    for col in result.keys()
                ]
                rows = result.fetchall()
                data = [
                    {col: _convert_value(val) for col, val in zip(result.keys(), row)}
                    for row in rows
                ]
            else:
                columns = []
                data = []

            return {
                "data": data,
                "columns": columns,
                "row_count": len(data),
            }
        except Exception as e:
            await session.rollback()
            raise e


async def get_table_ddl_for_target(
    table_name: str,
    target_id: str,
    schema: str = "public",
) -> str:
    """
    Get DDL (CREATE TABLE statement) for a table from a specific target.

    Args:
        table_name: Name of the table
        target_id: Target database ID
        schema: Schema name (default: public)

    Returns:
        DDL string
    """
    sql = """
    SELECT
        'CREATE TABLE ' || c.table_schema || '.' || c.table_name || ' (' ||
        string_agg(
            c.column_name || ' ' || c.data_type ||
            CASE WHEN c.is_nullable = 'NO' THEN ' NOT NULL' ELSE '' END ||
            CASE WHEN c.column_default IS NOT NULL THEN ' DEFAULT ' || c.column_default ELSE '' END,
            ', '
        ) || ');' as ddl
    FROM information_schema.columns c
    WHERE c.table_name = :table_name
      AND c.table_schema = :schema
    GROUP BY c.table_schema, c.table_name
    """

    result = await execute_query_on_target(
        sql, target_id, {"table_name": table_name, "schema": schema}
    )
    if result["data"]:
        return result["data"][0].get("ddl", "")
    return ""
