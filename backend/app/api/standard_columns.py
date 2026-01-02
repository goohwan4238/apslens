"""API endpoints for standard column definition management."""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.models.standard_column import (
    StandardColumnCreate,
    StandardColumnUpdate,
    StandardColumnResponse,
    StandardColumnListResponse,
    ApplyStandardColumnsRequest,
    ApplyStandardColumnsResponse,
    ApplyResultItem,
)
from app.models.db_models import (
    TargetDatabaseModel,
    StandardColumnDefinitionModel,
    FKRelationshipModel,
)
from app.services.database import get_session

router = APIRouter(prefix="/api/standard-columns", tags=["standard-columns"])


def _model_to_response(model: StandardColumnDefinitionModel) -> StandardColumnResponse:
    """Convert ORM model to response model."""
    return StandardColumnResponse(
        id=str(model.id),
        target_id=str(model.target_id),
        base_column=model.base_column,
        synonyms=model.synonyms or [],
        description=model.description,
        keywords=model.keywords or [],
        fk_target_table=model.fk_target_table,
        fk_target_column=model.fk_target_column,
        display_column=model.display_column,
        is_active=model.is_active,
        created_at=model.created_at.isoformat() if model.created_at else None,
        updated_at=model.updated_at.isoformat() if model.updated_at else None,
    )


@router.get("", response_model=StandardColumnListResponse)
async def list_standard_columns(
    target_id: str = Query(..., description="Target database ID"),
    include_inactive: bool = Query(False, description="Include inactive columns"),
):
    """List all standard column definitions for a target."""
    async with await get_session() as session:
        query = select(StandardColumnDefinitionModel).where(
            StandardColumnDefinitionModel.target_id == UUID(target_id)
        )

        if not include_inactive:
            query = query.where(StandardColumnDefinitionModel.is_active == True)

        query = query.order_by(StandardColumnDefinitionModel.base_column)
        result = await session.execute(query)
        columns = result.scalars().all()

        return StandardColumnListResponse(
            columns=[_model_to_response(c) for c in columns],
            total=len(columns),
        )


@router.get("/{column_id}", response_model=StandardColumnResponse)
async def get_standard_column(column_id: str):
    """Get a standard column by ID."""
    async with await get_session() as session:
        result = await session.execute(
            select(StandardColumnDefinitionModel).where(
                StandardColumnDefinitionModel.id == UUID(column_id)
            )
        )
        column = result.scalar_one_or_none()

        if not column:
            raise HTTPException(status_code=404, detail="Standard column not found")

        return _model_to_response(column)


@router.post("", response_model=StandardColumnResponse)
async def create_standard_column(create: StandardColumnCreate):
    """Create a new standard column definition."""
    async with await get_session() as session:
        # Check if already exists
        existing = await session.execute(
            select(StandardColumnDefinitionModel).where(
                StandardColumnDefinitionModel.target_id == UUID(create.target_id),
                StandardColumnDefinitionModel.base_column == create.base_column,
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=409,
                detail=f"Standard column already exists: {create.base_column}"
            )

        column = StandardColumnDefinitionModel(
            target_id=UUID(create.target_id),
            base_column=create.base_column,
            synonyms=create.synonyms,
            description=create.description,
            keywords=create.keywords,
            fk_target_table=create.fk_target_table,
            fk_target_column=create.fk_target_column,
            display_column=create.display_column,
            is_active=True,
        )
        session.add(column)
        await session.commit()
        await session.refresh(column)

        return _model_to_response(column)


@router.put("/{column_id}", response_model=StandardColumnResponse)
async def update_standard_column(column_id: str, update: StandardColumnUpdate):
    """Update a standard column definition."""
    async with await get_session() as session:
        result = await session.execute(
            select(StandardColumnDefinitionModel).where(
                StandardColumnDefinitionModel.id == UUID(column_id)
            )
        )
        column = result.scalar_one_or_none()

        if not column:
            raise HTTPException(status_code=404, detail="Standard column not found")

        # Update fields
        if update.synonyms is not None:
            column.synonyms = update.synonyms
        if update.description is not None:
            column.description = update.description
        if update.keywords is not None:
            column.keywords = update.keywords
        if update.fk_target_table is not None:
            column.fk_target_table = update.fk_target_table
        if update.fk_target_column is not None:
            column.fk_target_column = update.fk_target_column
        if update.display_column is not None:
            column.display_column = update.display_column
        if update.is_active is not None:
            column.is_active = update.is_active

        await session.commit()
        await session.refresh(column)

        return _model_to_response(column)


@router.delete("/{column_id}")
async def delete_standard_column(column_id: str):
    """Soft delete a standard column (set is_active = false)."""
    async with await get_session() as session:
        result = await session.execute(
            select(StandardColumnDefinitionModel).where(
                StandardColumnDefinitionModel.id == UUID(column_id)
            )
        )
        column = result.scalar_one_or_none()

        if not column:
            raise HTTPException(status_code=404, detail="Standard column not found")

        column.is_active = False
        await session.commit()

        return {"message": f"Standard column deleted: {column.base_column}"}


@router.post("/apply", response_model=ApplyStandardColumnsResponse)
async def apply_standard_columns(
    target_id: str = Query(..., description="Target database ID"),
    request: ApplyStandardColumnsRequest = ApplyStandardColumnsRequest(),
):
    """Apply standard column definitions to out/rpt tables.

    Adds missing descriptions and FK relationships based on standard column definitions.
    """
    async with await get_session() as session:
        # Load standard column definitions
        result = await session.execute(
            select(StandardColumnDefinitionModel).where(
                StandardColumnDefinitionModel.target_id == UUID(target_id),
                StandardColumnDefinitionModel.is_active == True
            )
        )
        standard_columns = result.scalars().all()

        if not standard_columns:
            return ApplyStandardColumnsResponse(
                dry_run=request.dry_run,
                summary={
                    "standard_columns_loaded": 0,
                    "message": "No standard columns defined for this target"
                },
                descriptions_to_add=[],
                fks_to_add=[],
            )

        # Build lookup dict
        column_lookup = {}
        for std_col in standard_columns:
            column_lookup[std_col.base_column] = std_col
            for syn in (std_col.synonyms or []):
                column_lookup[syn] = std_col

        # Get out/rpt columns
        result = await session.execute(text("""
            SELECT DISTINCT table_name, column_name
            FROM schema_descriptions
            WHERE (table_name LIKE 'out_%' OR table_name LIKE 'rpt_%')
              AND column_name IS NOT NULL
              AND column_name LIKE '%_id'
            ORDER BY table_name, column_name
        """))
        out_rpt_columns = [(row[0], row[1]) for row in result]

        # Get existing descriptions
        result = await session.execute(text("""
            SELECT table_name, column_name
            FROM schema_descriptions
            WHERE (table_name LIKE 'out_%' OR table_name LIKE 'rpt_%')
              AND column_name LIKE '%_id'
              AND description IS NOT NULL
              AND description != ''
        """))
        existing_descriptions = {(row[0], row[1]) for row in result}

        # Get existing FKs
        result = await session.execute(text("""
            SELECT source_table, source_column
            FROM fk_relationships
            WHERE (source_table LIKE 'out_%' OR source_table LIKE 'rpt_%')
              AND source_column LIKE '%_id'
        """))
        existing_fks = {(row[0], row[1]) for row in result}

        # Find missing items
        descriptions_to_add = []
        fks_to_add = []
        matched = 0

        for table_name, column_name in out_rpt_columns:
            if column_name not in column_lookup:
                continue

            matched += 1
            std_col = column_lookup[column_name]

            # Check description
            if (table_name, column_name) not in existing_descriptions and std_col.description:
                descriptions_to_add.append(ApplyResultItem(
                    table_name=table_name,
                    column_name=column_name,
                    description=std_col.description,
                ))

            # Check FK
            if (table_name, column_name) not in existing_fks and std_col.fk_target_table:
                fks_to_add.append(ApplyResultItem(
                    table_name=table_name,
                    column_name=column_name,
                    target_table=std_col.fk_target_table,
                    target_column=std_col.fk_target_column,
                    display_column=std_col.display_column,
                ))

        # Apply if not dry run
        applied_descriptions = 0
        applied_fks = 0

        if not request.dry_run:
            # Apply descriptions
            for item in descriptions_to_add:
                await session.execute(text("""
                    UPDATE schema_descriptions
                    SET description = :description, updated_at = NOW()
                    WHERE table_name = :table_name
                      AND column_name = :column_name
                      AND (description IS NULL OR description = '')
                """), {
                    "table_name": item.table_name,
                    "column_name": item.column_name,
                    "description": item.description,
                })
                applied_descriptions += 1

            # Apply FKs
            for item in fks_to_add:
                stmt = insert(FKRelationshipModel).values(
                    source_table=item.table_name,
                    source_column=item.column_name,
                    target_table=item.target_table,
                    target_column=item.target_column,
                    display_column=item.display_column,
                )
                stmt = stmt.on_conflict_do_nothing(
                    index_elements=['source_table', 'source_column', 'target_table', 'target_column']
                )
                result = await session.execute(stmt)
                if result.rowcount > 0:
                    applied_fks += 1

            await session.commit()

        return ApplyStandardColumnsResponse(
            dry_run=request.dry_run,
            summary={
                "standard_columns_loaded": len(standard_columns),
                "column_mappings": len(column_lookup),
                "out_rpt_columns_found": len(out_rpt_columns),
                "matched_columns": matched,
                "descriptions_to_add": len(descriptions_to_add),
                "fks_to_add": len(fks_to_add),
                "descriptions_applied": applied_descriptions if not request.dry_run else None,
                "fks_applied": applied_fks if not request.dry_run else None,
            },
            descriptions_to_add=descriptions_to_add,
            fks_to_add=fks_to_add,
        )
