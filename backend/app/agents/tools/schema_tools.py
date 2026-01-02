"""Schema-related tools for the SQL agent."""

from typing import Any, Dict, List

from langchain_core.tools import tool

from app.services.vector_store import VectorStoreService
from app.services.database import get_table_ddl
from app.services.fk_relationship_service import get_code_reference_for_tables


@tool
async def search_schema(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """
    Search for relevant database tables and columns based on natural language query.

    Args:
        query: Natural language description of what data is needed
        top_k: Number of results to return

    Returns:
        List of relevant table information with similarity scores
    """
    vector_service = VectorStoreService()
    results = await vector_service.search(query, top_k=top_k)
    return results


@tool
async def get_table_details(table_name: str, schema: str = "public") -> str:
    """
    Get detailed DDL (CREATE TABLE statement) for a specific table.

    Args:
        table_name: Name of the table
        schema: Database schema name

    Returns:
        DDL string for the table
    """
    ddl = await get_table_ddl(table_name, schema)
    return ddl


def format_schema_context(tables: List[Dict[str, Any]]) -> str:
    """
    Format schema search results into context string for LLM.

    Args:
        tables: List of table information from vector search

    Returns:
        Formatted string describing the relevant schema
    """
    if not tables:
        return "No relevant tables found."

    context_parts = ["### Relevant Database Schema\n"]

    # 주요 테이블과 FK 참조 테이블 분리
    primary_tables = [t for t in tables if not t.get("metadata", {}).get("is_fk_referenced")]
    fk_referenced_tables = [t for t in tables if t.get("metadata", {}).get("is_fk_referenced")]

    table_names = []

    # 주요 테이블 먼저 표시
    if primary_tables:
        context_parts.append("#### Primary Tables (직접 검색됨)\n")
        for table in primary_tables:
            table_name = table.get("table_name", "unknown")
            table_names.append(table_name)
            content = table.get("content", "")
            similarity = table.get("similarity", 0)
            metadata = table.get("metadata", {})

            context_parts.append(f"**Table: {table_name}** (relevance: {similarity:.2f})")
            context_parts.append(f"{content}")

            # Add column list if available
            columns = metadata.get("columns", "")
            if columns:
                context_parts.append(f"Columns: {columns}")

            # Add FK relationships if available
            foreign_keys = metadata.get("foreign_keys", "")
            if foreign_keys:
                context_parts.append(f"**Foreign Keys: {foreign_keys}**")

            context_parts.append("")  # Empty line separator

    # FK 참조 테이블 표시
    if fk_referenced_tables:
        context_parts.append("#### FK Referenced Tables (JOIN 시 필요)\n")
        for table in fk_referenced_tables:
            table_name = table.get("table_name", "unknown")
            table_names.append(table_name)
            content = table.get("content", "")
            metadata = table.get("metadata", {})

            context_parts.append(f"**Table: {table_name}** (FK 참조)")
            context_parts.append(f"{content}")

            # Add column list if available
            columns = metadata.get("columns", "")
            if columns:
                context_parts.append(f"Columns: {columns}")

            # Add FK relationships if available
            foreign_keys = metadata.get("foreign_keys", "")
            if foreign_keys:
                context_parts.append(f"**Foreign Keys: {foreign_keys}**")

            context_parts.append("")  # Empty line separator

    # Add code reference information for the found tables
    code_ref_context = get_code_reference_for_tables(table_names)
    if code_ref_context:
        context_parts.append(code_ref_context)

    return "\n".join(context_parts)
