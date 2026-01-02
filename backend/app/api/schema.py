"""Schema API endpoints."""

import io
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from pydantic import BaseModel, Field

from app.services.schema_sync import SchemaExtractor
from app.services.vector_store import VectorStoreService
from app.services.schema_description_service import get_schema_description_service
from app.services.target_database_service import get_target_database_service
from app.services.fk_relationship_service import (
    FKRelationshipService,
    clear_cache as clear_fk_cache,
)
from app.services.database import get_session


from app.models.schema_description import (
    SchemaDescriptionResponse,
    TableDescriptionsResponse,
    SyncWithDescriptionsResponse,
)

router = APIRouter()


async def get_target_name(target_id: Optional[str]) -> Optional[str]:
    """Get target name from target_id for VectorStoreService.

    If target_id is None, returns the default target's name.
    """
    target_service = get_target_database_service()

    if target_id:
        target = await target_service.get_target(target_id)
    else:
        # Get default target when target_id is not provided
        target = await target_service.get_default_target()

    return target.name if target else None


class SyncResponse(BaseModel):
    """Schema sync response."""

    synced_tables: int
    synced_columns: int
    duration_ms: int


class TableInfo(BaseModel):
    """Table information."""

    name: str
    schema_name: str = "public"
    row_count: Optional[int] = None
    description: Optional[str] = None
    columns: List[dict] = Field(default_factory=list)


class SchemaSearchResult(BaseModel):
    """Schema search result."""

    table_name: str
    content: str
    similarity: float
    metadata: dict


@router.post("/schema/sync")
async def sync_schema(
    sync_fk: bool = True,
    target_id: Optional[str] = None,
) -> SyncWithDescriptionsResponse:
    """
    Synchronize database schema to vector store.

    Extracts all table and column metadata from PostgreSQL,
    merges user-defined descriptions, and stores embeddings in ChromaDB.
    Optionally syncs FK relationships.

    Args:
        sync_fk: If True (default), also sync FK relationships from DDL and naming conventions
    """
    import time

    start_time = time.time()

    try:
        extractor = SchemaExtractor(target_id=target_id)
        tables = await extractor.extract_all_tables()

        # Get user descriptions for vectorization
        desc_service = get_schema_description_service(target_id=target_id)
        user_descriptions = await desc_service.get_descriptions_for_vectorization()

        # Get target_name for target-specific vector store collection
        target_name = await get_target_name(target_id)
        vector_store = VectorStoreService(target_name=target_name)
        await vector_store.store_schema(tables, user_descriptions)

        # Optionally sync FK relationships
        fk_synced = 0
        if sync_fk:
            try:
                async with await get_session() as session:
                    fk_service = FKRelationshipService(session)
                    fk_result = await fk_service.sync_inferred_relationships(overwrite=False)
                    fk_synced = fk_result["created"]
                    clear_fk_cache()
            except Exception as fk_error:
                # Log but don't fail the entire sync
                import logging
                logging.getLogger(__name__).warning(f"FK sync warning: {fk_error}")

        total_columns = sum(len(t.get("columns", [])) for t in tables)
        duration_ms = int((time.time() - start_time) * 1000)

        return SyncWithDescriptionsResponse(
            synced_tables=len(tables),
            synced_columns=total_columns,
            descriptions_applied=len(user_descriptions),
            duration_ms=duration_ms,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schema/tables")
async def get_tables(target_id: Optional[str] = None) -> List[TableInfo]:
    """Get all tables from the database."""
    try:
        extractor = SchemaExtractor(target_id=target_id)
        tables = await extractor.extract_all_tables()

        return [
            TableInfo(
                name=t["name"],
                schema_name=t.get("schema", "public"),
                row_count=t.get("row_count"),
                description=t.get("description"),
                columns=t.get("columns", []),
            )
            for t in tables
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schema/search")
async def search_schema(
    q: str,
    top_k: int = 5,
    target_id: Optional[str] = None,
) -> List[SchemaSearchResult]:
    """
    Search for relevant tables/columns using semantic search.

    Args:
        q: Search query
        top_k: Maximum number of results to return
    """
    try:
        target_name = await get_target_name(target_id)
        vector_store = VectorStoreService(target_name=target_name)
        results = await vector_store.search(query=q, top_k=top_k)

        return [
            SchemaSearchResult(
                table_name=r.get("table_name", ""),
                content=r.get("content", ""),
                similarity=r.get("similarity", 0.0),
                metadata=r.get("metadata", {}),
            )
            for r in results
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============== Description Endpoints ==============


class DescriptionSaveRequest(BaseModel):
    """Request model for saving description."""

    description: str = Field(..., min_length=1, max_length=2000)
    keywords: List[str] = Field(default_factory=list)


class DescriptionSaveResponse(BaseModel):
    """Response model for saving description."""

    success: bool
    description: SchemaDescriptionResponse
    vector_updated: bool


@router.get("/schema/descriptions")
async def list_descriptions(target_id: Optional[str] = None) -> List[SchemaDescriptionResponse]:
    """Get all schema descriptions."""
    try:
        service = get_schema_description_service(target_id=target_id)
        return await service.list_descriptions()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============== Excel Export/Import Endpoints ==============
# NOTE: These routes MUST be defined BEFORE /{table_name} routes


class ImportResult(BaseModel):
    """Result of Excel import operation."""

    success: bool
    total_rows: int
    imported: int
    updated: int
    skipped: int
    errors: List[str]


@router.get("/schema/descriptions/export")
async def export_descriptions_to_excel(target_id: Optional[str] = None):
    """
    Export all schema descriptions and FK relationships to Excel file.

    Returns an Excel file with:
    - Sheet 1: Schema descriptions with FK columns integrated
    - Sheet 2: Instructions for editing and importing
    """
    try:
        # Get all tables with their metadata
        extractor = SchemaExtractor(target_id=target_id)
        tables = await extractor.extract_all_tables()

        # Get all descriptions
        service = get_schema_description_service(target_id=target_id)
        descriptions = await service.list_descriptions()

        # Get all FK relationships - extract data while in session context
        fk_lookup = {}
        async with await get_session() as session:
            fk_service = FKRelationshipService(session, target_id=target_id)
            fk_relationships = await fk_service.get_all_relationships(active_only=False)

            # Extract FK data to dictionaries while still in session
            for fk in fk_relationships:
                key = (fk.source_table, fk.source_column)
                fk_lookup[key] = {
                    "target_table": fk.target_table,
                    "target_column": fk.target_column,
                    "display_column": fk.display_column,
                    "is_active": fk.is_active,
                }

        # Create description lookup
        desc_lookup = {}
        for desc in descriptions:
            key = (desc.table_name, desc.column_name or "")
            desc_lookup[key] = desc

        # Create workbook
        wb = Workbook()

        # Define styles
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        fk_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")

        # ============== Sheet 1: Schema Descriptions with FK ==============
        ws = wb.active
        ws.title = "Schema Descriptions"

        # Headers including FK columns
        headers = [
            "table_name", "column_name", "column_type",
            "description", "keywords",
            "fk_target_table", "fk_target_column", "fk_display_column", "fk_is_active"
        ]
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border

        # Set column widths
        ws.column_dimensions["A"].width = 25  # table_name
        ws.column_dimensions["B"].width = 25  # column_name
        ws.column_dimensions["C"].width = 15  # column_type
        ws.column_dimensions["D"].width = 50  # description
        ws.column_dimensions["E"].width = 35  # keywords
        ws.column_dimensions["F"].width = 20  # fk_target_table
        ws.column_dimensions["G"].width = 18  # fk_target_column
        ws.column_dimensions["H"].width = 20  # fk_display_column
        ws.column_dimensions["I"].width = 12  # fk_is_active

        # Add data rows
        row_num = 2
        for table in sorted(tables, key=lambda t: t["name"]):
            table_name = table["name"]

            # Add table-level row
            table_key = (table_name, "")
            table_desc = desc_lookup.get(table_key)

            ws.cell(row=row_num, column=1, value=table_name).border = thin_border
            ws.cell(row=row_num, column=2, value="").border = thin_border
            ws.cell(row=row_num, column=3, value="[TABLE]").border = thin_border
            ws.cell(
                row=row_num, column=4, value=table_desc.description if table_desc else ""
            ).border = thin_border
            ws.cell(
                row=row_num,
                column=5,
                value=", ".join(table_desc.keywords) if table_desc else "",
            ).border = thin_border
            # FK columns empty for table-level rows
            for col in range(6, 10):
                ws.cell(row=row_num, column=col, value="").border = thin_border

            # Highlight table rows
            table_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
            for col in range(1, 10):
                ws.cell(row=row_num, column=col).fill = table_fill

            row_num += 1

            # Add column-level rows
            for column in table.get("columns", []):
                column_name = column["name"]
                column_type = column.get("type", "")
                column_key = (table_name, column_name)
                column_desc = desc_lookup.get(column_key)
                column_fk = fk_lookup.get(column_key)

                ws.cell(row=row_num, column=1, value=table_name).border = thin_border
                ws.cell(row=row_num, column=2, value=column_name).border = thin_border
                ws.cell(row=row_num, column=3, value=column_type).border = thin_border
                ws.cell(
                    row=row_num, column=4, value=column_desc.description if column_desc else ""
                ).border = thin_border
                ws.cell(
                    row=row_num,
                    column=5,
                    value=", ".join(column_desc.keywords) if column_desc else "",
                ).border = thin_border

                # FK columns
                if column_fk:
                    ws.cell(row=row_num, column=6, value=column_fk["target_table"]).border = thin_border
                    ws.cell(row=row_num, column=7, value=column_fk["target_column"]).border = thin_border
                    ws.cell(row=row_num, column=8, value=column_fk["display_column"] or "").border = thin_border
                    ws.cell(row=row_num, column=9, value="TRUE" if column_fk["is_active"] else "FALSE").border = thin_border
                    # Highlight FK columns
                    for col in range(1, 10):
                        ws.cell(row=row_num, column=col).fill = fk_fill
                else:
                    for col in range(6, 10):
                        ws.cell(row=row_num, column=col, value="").border = thin_border

                row_num += 1

        # Freeze header row
        ws.freeze_panes = "A2"

        # ============== Sheet 2: Instructions ==============
        ws_instructions = wb.create_sheet(title="Instructions")
        instructions = [
            ["Schema & FK Relationships Export/Import Guide"],
            [""],
            ["=== Column Definitions ==="],
            [""],
            ["Basic Columns:"],
            ["  - table_name: Name of the database table (required, do not modify)"],
            ["  - column_name: Name of the column (leave empty for table-level, do not modify)"],
            ["  - column_type: Data type of column (read-only, for reference)"],
            ["  - description: Description text for the table or column (editable)"],
            ["  - keywords: Comma-separated keywords for semantic search (editable)"],
            [""],
            ["FK Relationship Columns:"],
            ["  - fk_target_table: Referenced table name (e.g., 'customers', 'codes')"],
            ["  - fk_target_column: Referenced column, usually 'id' (default: 'id')"],
            ["  - fk_display_column: Column to show instead of ID (e.g., 'name', 'code_name')"],
            ["  - fk_is_active: Whether this FK is active (TRUE/FALSE)"],
            [""],
            ["=== Color Coding ==="],
            [""],
            ["  - Green rows: Table-level entries"],
            ["  - Yellow rows: Columns with FK relationships defined"],
            [""],
            ["=== How to Edit ==="],
            [""],
            ["For Schema Descriptions:"],
            ["  1. Edit the 'description' and 'keywords' columns as needed"],
            ["  2. Keywords should be separated by commas (e.g., 'user, account, login')"],
            [""],
            ["For FK Relationships:"],
            ["  1. Fill fk_target_table to create a new FK relationship"],
            ["  2. fk_target_column defaults to 'id' if not specified"],
            ["  3. Set fk_display_column for user-friendly display (e.g., 'name')"],
            ["  4. Set fk_is_active to FALSE to disable, TRUE to enable"],
            ["  5. Clear all FK columns to remove FK relationship"],
            [""],
            ["=== How to Import ==="],
            [""],
            ["  1. Save the edited file"],
            ["  2. Use the 'Upload' button in the Schema page"],
            ["  3. Empty descriptions will be skipped (not deleted)"],
            ["  4. FK entries will be created/updated based on fk_target_table value"],
        ]
        for row_idx, row_data in enumerate(instructions, 1):
            ws_instructions.cell(row=row_idx, column=1, value=row_data[0] if row_data else "")

        # Style instructions header
        ws_instructions.cell(row=1, column=1).font = Font(bold=True, size=14)
        ws_instructions.column_dimensions["A"].width = 80

        # Save to bytes buffer
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"schema_with_fk_{timestamp}.xlsx"

        return StreamingResponse(
            buffer,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/schema/descriptions/import")
async def import_descriptions_from_excel(
    file: UploadFile = File(...),
    target_id: Optional[str] = None,
) -> ImportResult:
    """
    Import schema descriptions and FK relationships from Excel file.

    Expects an Excel file with columns:
    - table_name, column_name, column_type, description, keywords
    - fk_target_table, fk_target_column, fk_display_column, fk_is_active (optional FK columns)

    Only rows with non-empty required fields are processed.
    FK relationships are created/updated when fk_target_table is provided.
    """
    # Validate file type
    if not file.filename or not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(
            status_code=400, detail="Invalid file format. Please upload an Excel file (.xlsx or .xls)"
        )

    try:
        # Read the uploaded file
        contents = await file.read()
        buffer = io.BytesIO(contents)

        # Load workbook
        wb = load_workbook(buffer, read_only=True, data_only=True)

        # Get existing tables for validation
        extractor = SchemaExtractor(target_id=target_id)
        tables = await extractor.extract_all_tables()
        valid_tables = {t["name"] for t in tables}
        valid_columns = {}
        for t in tables:
            valid_columns[t["name"]] = {c["name"] for c in t.get("columns", [])}

        # Process the sheet (includes both descriptions and FK)
        result = await _process_descriptions_sheet(wb, tables, valid_tables, valid_columns, target_id)

        return result

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process Excel file: {str(e)}")


async def _process_descriptions_sheet(wb, tables, valid_tables, valid_columns, target_id: Optional[str] = None) -> ImportResult:
    """Process the Schema Descriptions sheet (including FK columns)."""
    # Find the data sheet (first sheet or "Schema Descriptions")
    if "Schema Descriptions" in wb.sheetnames:
        ws = wb["Schema Descriptions"]
    else:
        ws = wb.active

    if ws is None:
        return ImportResult(
            success=False,
            total_rows=0,
            imported=0,
            updated=0,
            skipped=0,
            errors=["No worksheet found in the Excel file"],
        )

    # Get header row to find column indices
    headers = []
    for cell in ws[1]:
        headers.append(str(cell.value).lower() if cell.value else "")

    # Validate required columns
    required_cols = ["table_name", "description"]
    for col in required_cols:
        if col not in headers:
            return ImportResult(
                success=False,
                total_rows=0,
                imported=0,
                updated=0,
                skipped=0,
                errors=[f"Missing required column: {col}"],
            )

    # Get column indices
    col_indices = {
        "table_name": headers.index("table_name"),
        "column_name": headers.index("column_name") if "column_name" in headers else -1,
        "description": headers.index("description"),
        "keywords": headers.index("keywords") if "keywords" in headers else -1,
        # FK columns (new format)
        "fk_target_table": headers.index("fk_target_table") if "fk_target_table" in headers else -1,
        "fk_target_column": headers.index("fk_target_column") if "fk_target_column" in headers else -1,
        "fk_display_column": headers.index("fk_display_column") if "fk_display_column" in headers else -1,
        "fk_is_active": headers.index("fk_is_active") if "fk_is_active" in headers else -1,
    }

    # Process data rows
    service = get_schema_description_service(target_id=target_id)
    target_name = await get_target_name(target_id)
    vector_store = VectorStoreService(target_name=target_name)

    total_rows = 0
    imported = 0
    updated = 0
    skipped = 0
    errors = []
    tables_to_update = set()
    fk_operations = []  # Collect FK operations to process after

    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        total_rows += 1

        try:
            # Extract values
            table_name = str(row[col_indices["table_name"]] or "").strip()
            column_name = (
                str(row[col_indices["column_name"]] or "").strip()
                if col_indices["column_name"] >= 0
                else ""
            )
            description = str(row[col_indices["description"]] or "").strip()
            keywords_str = (
                str(row[col_indices["keywords"]] or "").strip()
                if col_indices["keywords"] >= 0
                else ""
            )

            # Extract FK values
            fk_target_table = (
                str(row[col_indices["fk_target_table"]] or "").strip()
                if col_indices["fk_target_table"] >= 0 and row[col_indices["fk_target_table"]]
                else ""
            )
            fk_target_column = (
                str(row[col_indices["fk_target_column"]] or "").strip()
                if col_indices["fk_target_column"] >= 0 and row[col_indices["fk_target_column"]]
                else "id"
            )
            fk_display_column = (
                str(row[col_indices["fk_display_column"]] or "").strip()
                if col_indices["fk_display_column"] >= 0 and row[col_indices["fk_display_column"]]
                else ""
            )
            fk_is_active_str = (
                str(row[col_indices["fk_is_active"]] or "").strip().upper()
                if col_indices["fk_is_active"] >= 0 and row[col_indices["fk_is_active"]]
                else "TRUE"
            )
            fk_is_active = fk_is_active_str in ("TRUE", "1", "YES", "Y")

            # Skip rows without table_name
            if not table_name:
                skipped += 1
                continue

            # Validate table exists
            if table_name not in valid_tables:
                errors.append(f"Row {row_idx}: Unknown table '{table_name}'")
                skipped += 1
                continue

            # Validate column exists (if column_name provided)
            if column_name and column_name not in valid_columns.get(table_name, set()):
                errors.append(
                    f"Row {row_idx}: Unknown column '{column_name}' in table '{table_name}'"
                )
                skipped += 1
                continue

            # Process description if provided
            if description:
                # Parse keywords
                keywords = [k.strip() for k in keywords_str.split(",") if k.strip()]

                # Check if this is an update or new import
                existing = await service.get_description(
                    table_name, column_name if column_name else None
                )

                # Save description
                await service.save_description(
                    table_name=table_name,
                    column_name=column_name if column_name else None,
                    description=description,
                    keywords=keywords,
                )

                tables_to_update.add(table_name)

                if existing:
                    updated += 1
                else:
                    imported += 1
            else:
                skipped += 1

            # Collect FK operation if column has FK data
            if column_name and fk_target_table:
                # Validate FK target table exists
                if fk_target_table not in valid_tables:
                    errors.append(f"Row {row_idx}: Unknown FK target table '{fk_target_table}'")
                else:
                    fk_operations.append({
                        "row_idx": row_idx,
                        "source_table": table_name,
                        "source_column": column_name,
                        "target_table": fk_target_table,
                        "target_column": fk_target_column or "id",
                        "display_column": fk_display_column or None,
                        "is_active": fk_is_active,
                    })

        except Exception as row_error:
            errors.append(f"Row {row_idx}: {str(row_error)}")
            skipped += 1

    # Update vector store for affected tables
    for table_name in tables_to_update:
        try:
            table_info = next((t for t in tables if t["name"] == table_name), None)
            if table_info:
                table_descs = await service.get_table_descriptions(table_name)
                table_desc = (
                    table_descs.table_description.description
                    if table_descs.table_description
                    else None
                )
                table_keywords = (
                    table_descs.table_description.keywords
                    if table_descs.table_description
                    else []
                )
                column_descriptions = [
                    (cd.column_name, cd.description, cd.keywords)
                    for cd in table_descs.column_descriptions
                ]
                await vector_store.update_single_table(
                    table_name=table_name,
                    table_info=table_info,
                    table_desc=table_desc,
                    table_keywords=table_keywords,
                    column_descriptions=column_descriptions,
                )
        except Exception as ve:
            errors.append(f"Vector store update for '{table_name}': {str(ve)}")

    # Process FK operations
    fk_imported = 0
    fk_updated = 0
    if fk_operations:
        try:
            async with await get_session() as session:
                fk_service = FKRelationshipService(session)

                for fk_op in fk_operations:
                    try:
                        existing = await fk_service.get_relationship(
                            fk_op["source_table"], fk_op["source_column"]
                        )

                        if existing:
                            await fk_service.update_relationship(
                                fk_op["source_table"],
                                fk_op["source_column"],
                                target_table=fk_op["target_table"],
                                target_column=fk_op["target_column"],
                                display_column=fk_op["display_column"],
                                is_active=fk_op["is_active"],
                            )
                            fk_updated += 1
                        else:
                            await fk_service.create_relationship(
                                source_table=fk_op["source_table"],
                                source_column=fk_op["source_column"],
                                target_table=fk_op["target_table"],
                                target_column=fk_op["target_column"],
                                display_column=fk_op["display_column"],
                                inference_method="excel_import",
                                confidence=1.0,
                                is_verified=True,
                            )
                            fk_imported += 1

                    except Exception as fk_error:
                        errors.append(f"FK Row {fk_op['row_idx']}: {str(fk_error)}")

                await session.commit()
                clear_fk_cache()

        except Exception as fk_session_error:
            errors.append(f"FK processing error: {str(fk_session_error)}")

    return ImportResult(
        success=len(errors) == 0 or (imported + updated + fk_imported + fk_updated) > 0,
        total_rows=total_rows,
        imported=imported + fk_imported,
        updated=updated + fk_updated,
        skipped=skipped,
        errors=errors[:10],
    )


# ============== Dynamic Table Description Endpoints ==============


@router.get("/schema/descriptions/{table_name}")
async def get_table_descriptions(table_name: str) -> TableDescriptionsResponse:
    """Get all descriptions for a table (table + columns)."""
    try:
        service = get_schema_description_service()
        return await service.get_table_descriptions(table_name)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/schema/descriptions/{table_name}")
async def save_table_description(
    table_name: str,
    request: DescriptionSaveRequest,
    target_id: Optional[str] = None,
) -> DescriptionSaveResponse:
    """Save table-level description and update vector store."""
    try:
        service = get_schema_description_service(target_id=target_id)
        desc = await service.save_description(
            table_name=table_name,
            column_name=None,
            description=request.description,
            keywords=request.keywords,
        )

        # Update vector store for this table
        vector_updated = False
        try:
            extractor = SchemaExtractor(target_id=target_id)
            tables = await extractor.extract_all_tables()
            table_info = next((t for t in tables if t["name"] == table_name), None)

            if table_info:
                # Get all descriptions for this table
                table_descs = await service.get_table_descriptions(table_name)

                column_descriptions = [
                    (cd.column_name, cd.description, cd.keywords)
                    for cd in table_descs.column_descriptions
                ]

                target_name = await get_target_name(target_id)
                vector_store = VectorStoreService(target_name=target_name)
                await vector_store.update_single_table(
                    table_name=table_name,
                    table_info=table_info,
                    table_desc=desc.description,
                    table_keywords=desc.keywords,
                    column_descriptions=column_descriptions,
                )
                vector_updated = True
        except Exception as ve:
            print(f"Warning: Failed to update vector store: {ve}")

        return DescriptionSaveResponse(
            success=True,
            description=desc,
            vector_updated=vector_updated,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/schema/descriptions/{table_name}/{column_name}")
async def save_column_description(
    table_name: str,
    column_name: str,
    request: DescriptionSaveRequest,
    target_id: Optional[str] = None,
) -> DescriptionSaveResponse:
    """Save column-level description and update vector store."""
    try:
        service = get_schema_description_service(target_id=target_id)
        desc = await service.save_description(
            table_name=table_name,
            column_name=column_name,
            description=request.description,
            keywords=request.keywords,
        )

        # Update vector store for this table
        vector_updated = False
        try:
            extractor = SchemaExtractor(target_id=target_id)
            tables = await extractor.extract_all_tables()
            table_info = next((t for t in tables if t["name"] == table_name), None)

            if table_info:
                # Get all descriptions for this table
                table_descs = await service.get_table_descriptions(table_name)

                table_desc = table_descs.table_description.description if table_descs.table_description else None
                table_keywords = table_descs.table_description.keywords if table_descs.table_description else []

                column_descriptions = [
                    (cd.column_name, cd.description, cd.keywords)
                    for cd in table_descs.column_descriptions
                ]

                target_name = await get_target_name(target_id)
                vector_store = VectorStoreService(target_name=target_name)
                await vector_store.update_single_table(
                    table_name=table_name,
                    table_info=table_info,
                    table_desc=table_desc,
                    table_keywords=table_keywords,
                    column_descriptions=column_descriptions,
                )
                vector_updated = True
        except Exception as ve:
            print(f"Warning: Failed to update vector store: {ve}")

        return DescriptionSaveResponse(
            success=True,
            description=desc,
            vector_updated=vector_updated,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/schema/descriptions/{table_name}")
async def delete_table_description(table_name: str) -> dict:
    """Delete table-level description."""
    try:
        service = get_schema_description_service()
        deleted = await service.delete_description(table_name, column_name=None)
        return {"deleted": deleted}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/schema/descriptions/{table_name}/{column_name}")
async def delete_column_description(table_name: str, column_name: str) -> dict:
    """Delete column-level description."""
    try:
        service = get_schema_description_service()
        deleted = await service.delete_description(table_name, column_name)
        return {"deleted": deleted}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============== FK Relationship Endpoints ==============


class FKRelationshipResponse(BaseModel):
    """FK relationship response model."""

    id: str
    source_table: str
    source_column: str
    target_table: str
    target_column: str
    display_column: Optional[str]
    inference_method: str
    confidence: float
    is_verified: bool
    is_active: bool
    is_codes_reference: bool
    metadata: dict
    created_at: Optional[str]
    updated_at: Optional[str]


class FKRelationshipCreateRequest(BaseModel):
    """Request model for creating FK relationship."""

    source_table: str
    source_column: str
    target_table: str
    target_column: str = "id"
    display_column: Optional[str] = None
    metadata: Optional[dict] = None


class FKRelationshipUpdateRequest(BaseModel):
    """Request model for updating FK relationship."""

    target_table: Optional[str] = None
    target_column: Optional[str] = None
    display_column: Optional[str] = None
    is_active: Optional[bool] = None
    metadata: Optional[dict] = None


class FKSyncResponse(BaseModel):
    """Response model for FK sync operation."""

    created: int
    updated: int
    skipped: int


@router.get("/schema/fk-relationships")
async def list_fk_relationships(
    active_only: bool = True,
    target_id: Optional[str] = None,
) -> List[FKRelationshipResponse]:
    """
    Get all FK relationships.

    Args:
        active_only: If True, only return active relationships
        target_id: Optional target database ID to filter by
    """
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session, target_id=target_id)
            relationships = await service.get_all_relationships(active_only=active_only)

            return [
                FKRelationshipResponse(
                    id=str(fk.id),
                    source_table=fk.source_table,
                    source_column=fk.source_column,
                    target_table=fk.target_table,
                    target_column=fk.target_column,
                    display_column=fk.display_column,
                    inference_method=fk.inference_method,
                    confidence=fk.confidence,
                    is_verified=fk.is_verified,
                    is_active=fk.is_active,
                    is_codes_reference=fk.is_codes_reference,
                    metadata=fk.metadata_ or {},
                    created_at=fk.created_at.isoformat() if fk.created_at else None,
                    updated_at=fk.updated_at.isoformat() if fk.updated_at else None,
                )
                for fk in relationships
            ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schema/fk-relationships/{table_name}")
async def get_table_fk_relationships(table_name: str) -> List[FKRelationshipResponse]:
    """Get FK relationships for a specific table."""
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)
            relationships = await service.get_relationships_for_table(table_name)

            return [
                FKRelationshipResponse(
                    id=str(fk.id),
                    source_table=fk.source_table,
                    source_column=fk.source_column,
                    target_table=fk.target_table,
                    target_column=fk.target_column,
                    display_column=fk.display_column,
                    inference_method=fk.inference_method,
                    confidence=fk.confidence,
                    is_verified=fk.is_verified,
                    is_active=fk.is_active,
                    is_codes_reference=fk.is_codes_reference,
                    metadata=fk.metadata_ or {},
                    created_at=fk.created_at.isoformat() if fk.created_at else None,
                    updated_at=fk.updated_at.isoformat() if fk.updated_at else None,
                )
                for fk in relationships
            ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/schema/fk-relationships/sync")
async def sync_fk_relationships(overwrite: bool = False) -> FKSyncResponse:
    """
    Run FK inference and sync to database.

    This will:
    1. Extract FK relationships from DDL (information_schema)
    2. Infer FK relationships from naming conventions
    3. Sync to database (create new, optionally update existing)

    Args:
        overwrite: If True, update existing non-verified relationships
    """
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)
            result = await service.sync_inferred_relationships(overwrite=overwrite)

            # Clear cache to reload from DB
            clear_fk_cache()

            return FKSyncResponse(
                created=result["created"],
                updated=result["updated"],
                skipped=result["skipped"],
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/schema/fk-relationships")
async def create_fk_relationship(
    request: FKRelationshipCreateRequest,
) -> FKRelationshipResponse:
    """Create a new FK relationship manually."""
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)

            # Check if already exists
            existing = await service.get_relationship(
                request.source_table, request.source_column
            )
            if existing:
                raise HTTPException(
                    status_code=400,
                    detail=f"FK relationship already exists for {request.source_table}.{request.source_column}",
                )

            fk = await service.create_relationship(
                source_table=request.source_table,
                source_column=request.source_column,
                target_table=request.target_table,
                target_column=request.target_column,
                display_column=request.display_column,
                inference_method="manual",
                confidence=1.0,
                is_verified=True,  # Manual entries are considered verified
                metadata=request.metadata,
            )

            # Extract all values before commit to avoid lazy loading issues
            fk_id = str(fk.id)
            fk_source_table = fk.source_table
            fk_source_column = fk.source_column
            fk_target_table = fk.target_table
            fk_target_column = fk.target_column
            fk_display_column = fk.display_column
            fk_inference_method = fk.inference_method
            fk_confidence = fk.confidence
            fk_is_verified = fk.is_verified
            fk_is_active = fk.is_active
            fk_is_codes_reference = fk_target_table == "codes"
            fk_metadata = fk.metadata_ or {}
            fk_created_at = fk.created_at.isoformat() if fk.created_at else None
            fk_updated_at = fk.updated_at.isoformat() if fk.updated_at else None

            await session.commit()

            # Clear cache
            clear_fk_cache()

            return FKRelationshipResponse(
                id=fk_id,
                source_table=fk_source_table,
                source_column=fk_source_column,
                target_table=fk_target_table,
                target_column=fk_target_column,
                display_column=fk_display_column,
                inference_method=fk_inference_method,
                confidence=fk_confidence,
                is_verified=fk_is_verified,
                is_active=fk_is_active,
                is_codes_reference=fk_is_codes_reference,
                metadata=fk_metadata,
                created_at=fk_created_at,
                updated_at=fk_updated_at,
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/schema/fk-relationship/{source_table}/{source_column}")
async def get_fk_relationship(
    source_table: str,
    source_column: str,
) -> Optional[FKRelationshipResponse]:
    """Get a single FK relationship by source table and column."""
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)
            fk = await service.get_relationship(source_table, source_column)

            if not fk:
                return None

            # Extract all values while in session context
            fk_id = str(fk.id)
            fk_source_table = fk.source_table
            fk_source_column = fk.source_column
            fk_target_table = fk.target_table
            fk_target_column = fk.target_column
            fk_display_column = fk.display_column
            fk_inference_method = fk.inference_method
            fk_confidence = fk.confidence
            fk_is_verified = fk.is_verified
            fk_is_active = fk.is_active
            fk_is_codes_reference = fk_target_table == "codes"
            fk_metadata = fk.metadata_ or {}
            fk_created_at = fk.created_at.isoformat() if fk.created_at else None
            fk_updated_at = fk.updated_at.isoformat() if fk.updated_at else None

        return FKRelationshipResponse(
            id=fk_id,
            source_table=fk_source_table,
            source_column=fk_source_column,
            target_table=fk_target_table,
            target_column=fk_target_column,
            display_column=fk_display_column,
            inference_method=fk_inference_method,
            confidence=fk_confidence,
            is_verified=fk_is_verified,
            is_active=fk_is_active,
            is_codes_reference=fk_is_codes_reference,
            metadata=fk_metadata,
            created_at=fk_created_at,
            updated_at=fk_updated_at,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/schema/fk-relationships/{source_table}/{source_column}")
async def update_fk_relationship(
    source_table: str,
    source_column: str,
    request: FKRelationshipUpdateRequest,
) -> FKRelationshipResponse:
    """Update an existing FK relationship."""
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)

            # Build update kwargs
            update_kwargs = {}
            if request.target_table is not None:
                update_kwargs["target_table"] = request.target_table
            if request.target_column is not None:
                update_kwargs["target_column"] = request.target_column
            if request.display_column is not None:
                update_kwargs["display_column"] = request.display_column
            if request.is_active is not None:
                update_kwargs["is_active"] = request.is_active
            if request.metadata is not None:
                update_kwargs["metadata"] = request.metadata

            fk = await service.update_relationship(
                source_table, source_column, **update_kwargs
            )

            if not fk:
                raise HTTPException(
                    status_code=404,
                    detail=f"FK relationship not found for {source_table}.{source_column}",
                )

            # Extract all values before building response to avoid lazy loading issues
            fk_id = str(fk.id)
            fk_source_table = fk.source_table
            fk_source_column = fk.source_column
            fk_target_table = fk.target_table
            fk_target_column = fk.target_column
            fk_display_column = fk.display_column
            fk_inference_method = fk.inference_method
            fk_confidence = fk.confidence
            fk_is_verified = fk.is_verified
            fk_is_active = fk.is_active
            fk_is_codes_reference = fk_target_table == "codes"
            fk_metadata = fk.metadata_ or {}
            fk_created_at = fk.created_at.isoformat() if fk.created_at else None
            fk_updated_at = fk.updated_at.isoformat() if fk.updated_at else None

            await session.commit()

            # Clear cache
            clear_fk_cache()

            return FKRelationshipResponse(
                id=fk_id,
                source_table=fk_source_table,
                source_column=fk_source_column,
                target_table=fk_target_table,
                target_column=fk_target_column,
                display_column=fk_display_column,
                inference_method=fk_inference_method,
                confidence=fk_confidence,
                is_verified=fk_is_verified,
                is_active=fk_is_active,
                is_codes_reference=fk_is_codes_reference,
                metadata=fk_metadata,
                created_at=fk_created_at,
                updated_at=fk_updated_at,
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/schema/fk-relationships/{source_table}/{source_column}/verify")
async def verify_fk_relationship(
    source_table: str,
    source_column: str,
) -> FKRelationshipResponse:
    """Mark a FK relationship as verified by admin."""
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)

            fk = await service.verify_relationship(source_table, source_column)

            if not fk:
                raise HTTPException(
                    status_code=404,
                    detail=f"FK relationship not found for {source_table}.{source_column}",
                )

            # Extract all values before commit to avoid lazy loading issues
            fk_id = str(fk.id)
            fk_source_table = fk.source_table
            fk_source_column = fk.source_column
            fk_target_table = fk.target_table
            fk_target_column = fk.target_column
            fk_display_column = fk.display_column
            fk_inference_method = fk.inference_method
            fk_confidence = fk.confidence
            fk_is_verified = fk.is_verified
            fk_is_active = fk.is_active
            fk_is_codes_reference = fk_target_table == "codes"
            fk_metadata = fk.metadata_ or {}
            fk_created_at = fk.created_at.isoformat() if fk.created_at else None
            fk_updated_at = fk.updated_at.isoformat() if fk.updated_at else None

            await session.commit()

            # Clear cache
            clear_fk_cache()

            return FKRelationshipResponse(
                id=fk_id,
                source_table=fk_source_table,
                source_column=fk_source_column,
                target_table=fk_target_table,
                target_column=fk_target_column,
                display_column=fk_display_column,
                inference_method=fk_inference_method,
                confidence=fk_confidence,
                is_verified=fk_is_verified,
                is_active=fk_is_active,
                is_codes_reference=fk_is_codes_reference,
                metadata=fk_metadata,
                created_at=fk_created_at,
                updated_at=fk_updated_at,
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/schema/fk-relationships/{source_table}/{source_column}")
async def delete_fk_relationship(source_table: str, source_column: str) -> dict:
    """Delete a FK relationship."""
    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)
            deleted = await service.delete_relationship(source_table, source_column)

            if not deleted:
                raise HTTPException(
                    status_code=404,
                    detail=f"FK relationship not found for {source_table}.{source_column}",
                )

            await session.commit()

            # Clear cache
            clear_fk_cache()

            return {"deleted": True}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
