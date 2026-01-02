"""Query API endpoints."""

from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.database import execute_query, execute_query_on_target

router = APIRouter()


class QueryRequest(BaseModel):
    """Query execution request."""

    sql: str = Field(..., min_length=1)
    timeout_sec: int = Field(default=30, ge=1, le=60)
    target_id: Optional[str] = Field(
        default=None,
        description="Target database ID. If not provided, uses the default target."
    )


class ColumnInfo(BaseModel):
    """Column information in query result."""

    name: str
    type: str


class QueryResponse(BaseModel):
    """Query execution response."""

    data: List[dict]
    columns: List[ColumnInfo]
    row_count: int
    execution_time_ms: int


class ExplainResponse(BaseModel):
    """Query explain response."""

    plan: str
    estimated_cost: Optional[float] = None


@router.post("/query/execute")
async def execute_sql(request: QueryRequest) -> QueryResponse:
    """
    Execute a SQL query directly.

    Only SELECT queries are allowed.
    This endpoint is for admin/debugging purposes.
    """
    import time

    # Security check - only allow SELECT (including WITH/CTE)
    sql_upper = request.sql.strip().upper()
    if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH")):
        raise HTTPException(
            status_code=400,
            detail="Only SELECT queries are allowed (WITH/CTE syntax is also supported)",
        )

    # Check for dangerous keywords (using word boundaries to avoid false positives)
    # e.g., "update_datetime" column name should not trigger "UPDATE" detection
    import re
    dangerous_keywords = ["INSERT", "UPDATE", "DELETE", "DROP", "TRUNCATE", "ALTER"]
    for keyword in dangerous_keywords:
        # Use word boundary \b to match only standalone keywords
        pattern = rf"\b{keyword}\b"
        if re.search(pattern, sql_upper):
            raise HTTPException(
                status_code=400,
                detail=f"Query contains forbidden keyword: {keyword}",
            )

    try:
        start_time = time.time()

        # Get target_id - use provided or get default target
        target_id = request.target_id
        if not target_id:
            from app.services.target_database_service import get_target_database_service
            target_service = get_target_database_service()
            default_target = await target_service.get_default_target()
            if default_target:
                target_id = str(default_target.id)

        # Execute query on target database
        if target_id:
            result = await execute_query_on_target(
                sql=request.sql,
                target_id=target_id,
                timeout=request.timeout_sec,
            )
        else:
            # Fallback to meta database (should not happen normally)
            result = await execute_query(
                sql=request.sql,
                timeout=request.timeout_sec,
            )
        execution_time_ms = int((time.time() - start_time) * 1000)

        return QueryResponse(
            data=result["data"],
            columns=[
                ColumnInfo(name=c["name"], type=c["type"])
                for c in result["columns"]
            ],
            row_count=result["row_count"],
            execution_time_ms=execution_time_ms,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/query/explain")
async def explain_query(request: QueryRequest) -> ExplainResponse:
    """Get the execution plan for a SQL query."""
    try:
        explain_sql = f"EXPLAIN {request.sql}"

        # Get target_id - use provided or get default target
        target_id = request.target_id
        if not target_id:
            from app.services.target_database_service import get_target_database_service
            target_service = get_target_database_service()
            default_target = await target_service.get_default_target()
            if default_target:
                target_id = str(default_target.id)

        # Execute explain on target database
        if target_id:
            result = await execute_query_on_target(
                sql=explain_sql,
                target_id=target_id,
                timeout=request.timeout_sec,
            )
        else:
            # Fallback to meta database
            result = await execute_query(
                sql=explain_sql,
                timeout=request.timeout_sec,
            )

        plan_lines = [row.get("QUERY PLAN", "") for row in result["data"]]
        plan = "\n".join(plan_lines)

        return ExplainResponse(plan=plan)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
