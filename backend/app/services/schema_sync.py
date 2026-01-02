"""Schema extraction service for PostgreSQL."""

from typing import Any, Dict, List, Optional

from app.services.database import execute_query, execute_query_on_target


class SchemaExtractor:
    """Extract schema information from PostgreSQL database."""

    def __init__(self, target_id: Optional[str] = None):
        """Initialize SchemaExtractor.

        Args:
            target_id: Optional target database ID. If provided, queries will be
                       executed on the specified target database.
        """
        self.target_id = target_id

    async def _execute(
        self, sql: str, params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Execute query on target or default database."""
        if self.target_id:
            return await execute_query_on_target(sql, self.target_id, params)
        return await execute_query(sql, params)

    async def extract_all_tables(self, schema: str = "public") -> List[Dict[str, Any]]:
        """
        Extract all table information from the database.

        Args:
            schema: Database schema to extract from

        Returns:
            List of table information dictionaries
        """
        # Get all tables
        tables_sql = """
        SELECT
            t.table_name,
            t.table_schema,
            obj_description((t.table_schema || '.' || t.table_name)::regclass) as description
        FROM information_schema.tables t
        WHERE t.table_schema = :schema
          AND t.table_type = 'BASE TABLE'
        ORDER BY t.table_name
        """

        tables_result = await self._execute(tables_sql, {"schema": schema})
        tables = []

        for table_row in tables_result["data"]:
            table_name = table_row["table_name"]

            # Get columns for this table
            columns = await self.extract_columns(table_name, schema)

            # Get row count (approximate for large tables)
            row_count = await self.get_row_count(table_name, schema)

            # Get foreign keys
            foreign_keys = await self.extract_foreign_keys(table_name, schema)

            tables.append({
                "name": table_name,
                "schema": schema,
                "description": table_row.get("description"),
                "row_count": row_count,
                "columns": columns,
                "foreign_keys": foreign_keys,
            })

        return tables

    async def extract_columns(
        self,
        table_name: str,
        schema: str = "public",
    ) -> List[Dict[str, Any]]:
        """Extract column information for a table."""
        sql = """
        SELECT
            c.column_name,
            c.data_type,
            c.is_nullable,
            c.column_default,
            c.character_maximum_length,
            c.numeric_precision,
            col_description((c.table_schema || '.' || c.table_name)::regclass, c.ordinal_position) as description,
            CASE WHEN pk.column_name IS NOT NULL THEN true ELSE false END as is_primary_key
        FROM information_schema.columns c
        LEFT JOIN (
            SELECT kcu.column_name, kcu.table_name, kcu.table_schema
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
            WHERE tc.constraint_type = 'PRIMARY KEY'
        ) pk ON c.column_name = pk.column_name
            AND c.table_name = pk.table_name
            AND c.table_schema = pk.table_schema
        WHERE c.table_name = :table_name
          AND c.table_schema = :schema
        ORDER BY c.ordinal_position
        """

        result = await self._execute(sql, {"table_name": table_name, "schema": schema})

        columns = []
        for row in result["data"]:
            columns.append({
                "name": row["column_name"],
                "type": row["data_type"],
                "nullable": row["is_nullable"] == "YES",
                "default": row["column_default"],
                "description": row.get("description"),
                "is_primary_key": row.get("is_primary_key", False),
            })

        return columns

    async def extract_foreign_keys(
        self,
        table_name: str,
        schema: str = "public",
    ) -> List[Dict[str, Any]]:
        """Extract foreign key relationships for a table."""
        sql = """
        SELECT
            kcu.column_name,
            ccu.table_name AS foreign_table_name,
            ccu.column_name AS foreign_column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
            ON ccu.constraint_name = tc.constraint_name
            AND ccu.table_schema = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_name = :table_name
          AND tc.table_schema = :schema
        """

        result = await self._execute(sql, {"table_name": table_name, "schema": schema})

        foreign_keys = []
        for row in result["data"]:
            foreign_keys.append({
                "column": row["column_name"],
                "references_table": row["foreign_table_name"],
                "references_column": row["foreign_column_name"],
            })

        return foreign_keys

    async def get_row_count(
        self,
        table_name: str,
        schema: str = "public",
    ) -> int:
        """Get approximate row count for a table."""
        # Use pg_stat for approximate count (faster for large tables)
        sql = """
        SELECT reltuples::bigint AS row_count
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relname = :table_name
          AND n.nspname = :schema
        """

        result = await self._execute(sql, {"table_name": table_name, "schema": schema})

        if result["data"]:
            return result["data"][0].get("row_count", 0)
        return 0
