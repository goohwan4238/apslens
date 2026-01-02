"""FK Relationship Service for managing and inferring foreign key relationships.

This service provides:
1. FK relationship storage and retrieval from database
2. Automatic FK inference from DDL (information_schema)
3. FK inference from naming conventions
4. Display column inference for JOINs
5. Backwards-compatible interface with er_diagram_parser
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID as PyUUID

from sqlalchemy import select, text, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db_models import FKRelationshipModel
from app.services.database import get_session

logger = logging.getLogger(__name__)

# Cache for FK relationships
_fk_cache: Optional[Dict[str, List[Dict]]] = None


# Common display column patterns
DISPLAY_COLUMN_PATTERNS = {
    "users": "name",
    "resources": "name",
    "organizations": "org_name",
    "customers": "customer_name",
    "projects": "project_name",
    "codes": "code_name",
    "categories": "category_name",
    "estimates": "estimate_number",
    "support_request_types": "type_name",
    "approval_templates": "name",
}

# Column name to codes category mapping
CODES_CATEGORY_MAP = {
    "winning_rate_id": "수주확도",
    "revenue_type_id": "매출형태",
    "position_id": "직급",
    "role_id": "프로젝트역할",
    "grade_id": "기술등급",
    "industry_id": "업종",
    "leave_type_id": "휴가유형",
    "status_id": "상태",
    "type_id": "유형",
}


class FKRelationshipService:
    """Service for managing FK relationships."""

    def __init__(self, session: AsyncSession, target_id: Optional[str] = None):
        self.session = session
        self.target_id = target_id

    async def get_all_relationships(self, active_only: bool = True) -> List[FKRelationshipModel]:
        """Get all FK relationships from database."""
        query = select(FKRelationshipModel)
        if active_only:
            query = query.where(FKRelationshipModel.is_active == True)
        # Filter by target_id if specified (include legacy data without target_id)
        if self.target_id:
            target_uuid = PyUUID(self.target_id)
            query = query.where(
                or_(
                    FKRelationshipModel.target_id == target_uuid,
                    FKRelationshipModel.target_id.is_(None),  # Include legacy data
                )
            )
        query = query.order_by(FKRelationshipModel.source_table, FKRelationshipModel.source_column)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_relationships_for_table(self, table_name: str) -> List[FKRelationshipModel]:
        """Get FK relationships for a specific source table."""
        query = (
            select(FKRelationshipModel)
            .where(FKRelationshipModel.source_table == table_name.lower())
            .where(FKRelationshipModel.is_active == True)
        )
        # Filter by target_id if specified (include legacy data without target_id)
        if self.target_id:
            target_uuid = PyUUID(self.target_id)
            query = query.where(
                or_(
                    FKRelationshipModel.target_id == target_uuid,
                    FKRelationshipModel.target_id.is_(None),  # Include legacy data
                )
            )
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_relationship(self, source_table: str, source_column: str) -> Optional[FKRelationshipModel]:
        """Get a specific FK relationship."""
        query = (
            select(FKRelationshipModel)
            .where(FKRelationshipModel.source_table == source_table.lower())
            .where(FKRelationshipModel.source_column == source_column.lower())
        )
        # Filter by target_id if specified (include legacy data without target_id)
        if self.target_id:
            target_uuid = PyUUID(self.target_id)
            query = query.where(
                or_(
                    FKRelationshipModel.target_id == target_uuid,
                    FKRelationshipModel.target_id.is_(None),  # Include legacy data
                )
            )
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def create_relationship(
        self,
        source_table: str,
        source_column: str,
        target_table: str,
        target_column: str = "id",
        display_column: Optional[str] = None,
        inference_method: str = "manual",
        confidence: float = 1.0,
        is_verified: bool = False,
        metadata: Optional[Dict] = None,
    ) -> FKRelationshipModel:
        """Create a new FK relationship."""
        # Infer display column if not provided
        if display_column is None:
            display_column = self._infer_display_column(target_table)

        fk = FKRelationshipModel(
            source_table=source_table.lower(),
            source_column=source_column.lower(),
            target_table=target_table.lower(),
            target_column=target_column.lower(),
            display_column=display_column,
            inference_method=inference_method,
            confidence=confidence,
            is_verified=is_verified,
            metadata_=metadata or {},
            target_id=self.target_id,
        )
        self.session.add(fk)
        await self.session.flush()
        return fk

    async def update_relationship(
        self,
        source_table: str,
        source_column: str,
        **kwargs,
    ) -> Optional[FKRelationshipModel]:
        """Update an existing FK relationship."""
        fk = await self.get_relationship(source_table, source_column)
        if not fk:
            return None

        for key, value in kwargs.items():
            if key == "metadata":
                setattr(fk, "metadata_", value)
            elif hasattr(fk, key):
                setattr(fk, key, value)

        await self.session.flush()
        return fk

    async def delete_relationship(self, source_table: str, source_column: str) -> bool:
        """Delete a FK relationship."""
        fk = await self.get_relationship(source_table, source_column)
        if not fk:
            return False
        await self.session.delete(fk)
        return True

    async def verify_relationship(self, source_table: str, source_column: str) -> Optional[FKRelationshipModel]:
        """Mark a FK relationship as verified by admin."""
        return await self.update_relationship(source_table, source_column, is_verified=True)

    async def infer_from_ddl(self) -> List[Dict[str, Any]]:
        """
        Infer FK relationships from actual database DDL.
        Uses information_schema to find defined foreign keys.
        """
        sql = text("""
            SELECT
                tc.table_name AS source_table,
                kcu.column_name AS source_column,
                ccu.table_name AS target_table,
                ccu.column_name AS target_column
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
                ON ccu.constraint_name = tc.constraint_name
                AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
            AND tc.table_schema = 'public'
            ORDER BY tc.table_name, kcu.column_name
        """)

        result = await self.session.execute(sql)
        rows = result.fetchall()

        inferred = []
        for row in rows:
            inferred.append({
                "source_table": row.source_table,
                "source_column": row.source_column,
                "target_table": row.target_table,
                "target_column": row.target_column,
                "inference_method": "ddl",
                "confidence": 1.0,
            })

        logger.info(f"Inferred {len(inferred)} FK relationships from DDL")
        return inferred

    async def infer_from_naming(self, tables: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """
        Infer FK relationships from column naming conventions.
        Looks for columns ending with _id and matches to existing tables.
        """
        # Get all tables and columns
        sql = text("""
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
            ORDER BY table_name, ordinal_position
        """)
        result = await self.session.execute(sql)
        columns = result.fetchall()

        # Get all table names
        table_names = set()
        sql_tables = text("""
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
        """)
        result = await self.session.execute(sql_tables)
        for row in result.fetchall():
            table_names.add(row.table_name)

        inferred = []
        for row in columns:
            table_name = row.table_name
            column_name = row.column_name

            # Filter by tables if specified
            if tables and table_name not in tables:
                continue

            # Skip non-id columns
            if not column_name.endswith("_id"):
                continue

            # Skip primary key 'id'
            if column_name == "id":
                continue

            # Try to infer target table from column name
            target_table, confidence = self._infer_target_table(column_name, table_names)
            if target_table:
                inferred.append({
                    "source_table": table_name,
                    "source_column": column_name,
                    "target_table": target_table,
                    "target_column": "id",
                    "inference_method": "naming",
                    "confidence": confidence,
                })

        logger.info(f"Inferred {len(inferred)} FK relationships from naming conventions")
        return inferred

    def _infer_target_table(self, column_name: str, table_names: set) -> Tuple[Optional[str], float]:
        """Infer target table from column name."""
        # Remove _id suffix
        base_name = column_name[:-3]  # Remove '_id'

        # Direct match: column_name matches table_name
        # e.g., customer_id -> customers
        plural = base_name + "s"
        if plural in table_names:
            return plural, 0.9

        # e.g., category_id -> categories
        if base_name.endswith("y"):
            plural_ies = base_name[:-1] + "ies"
            if plural_ies in table_names:
                return plural_ies, 0.9

        # Exact match (rare but possible)
        if base_name in table_names:
            return base_name, 0.85

        # Common patterns
        common_mappings = {
            "parent_org": "organizations",
            "parent_project": "projects",
            "parent_category": "categories",
            "parent_code": "codes",
            "approver": "resources",
            "manager_resource": "resources",
            "sales_resource": "resources",
            "sales_resource2": "resources",
            "requester": "resources",
            "processor": "resources",
            "created_by": "users",
            "winning_rate": "codes",
            "revenue_type": "codes",
            "revenue_dept": "organizations",
            "position": "codes",
            "role": "codes",
            "grade": "codes",
            "industry": "codes",
            "leave_type": "codes",
            "type": "codes",
            "status": "codes",
        }

        if base_name in common_mappings:
            return common_mappings[base_name], 0.8

        return None, 0.0

    def _infer_display_column(self, target_table: str) -> str:
        """Infer the display column for a target table."""
        target_lower = target_table.lower()

        # Check known patterns
        if target_lower in DISPLAY_COLUMN_PATTERNS:
            return DISPLAY_COLUMN_PATTERNS[target_lower]

        # Default fallbacks
        if "name" in target_lower or target_lower.endswith("s"):
            return "name"

        return "id"

    async def sync_inferred_relationships(self, overwrite: bool = False) -> Dict[str, int]:
        """
        Sync inferred FK relationships to database.

        Args:
            overwrite: If True, update existing relationships

        Returns:
            Dict with counts: {"created": n, "updated": n, "skipped": n}
        """
        counts = {"created": 0, "updated": 0, "skipped": 0}

        # Get DDL-based FKs first (highest confidence)
        ddl_fks = await self.infer_from_ddl()

        # Get naming-based FKs
        naming_fks = await self.infer_from_naming()

        # Merge with DDL taking priority
        all_fks: Dict[Tuple[str, str], Dict] = {}
        for fk in naming_fks:
            key = (fk["source_table"], fk["source_column"])
            all_fks[key] = fk

        for fk in ddl_fks:
            key = (fk["source_table"], fk["source_column"])
            all_fks[key] = fk  # DDL overwrites naming

        # Sync to database
        for (source_table, source_column), fk_data in all_fks.items():
            existing = await self.get_relationship(source_table, source_column)

            if existing:
                if overwrite and not existing.is_verified:
                    # Update non-verified relationships
                    await self.update_relationship(
                        source_table,
                        source_column,
                        target_table=fk_data["target_table"],
                        target_column=fk_data["target_column"],
                        display_column=self._infer_display_column(fk_data["target_table"]),
                        inference_method=fk_data["inference_method"],
                        confidence=fk_data["confidence"],
                    )
                    counts["updated"] += 1
                else:
                    counts["skipped"] += 1
            else:
                # Create new relationship
                metadata = {}
                if fk_data["target_table"] == "codes" and source_column in CODES_CATEGORY_MAP:
                    metadata["category"] = CODES_CATEGORY_MAP[source_column]

                await self.create_relationship(
                    source_table=fk_data["source_table"],
                    source_column=fk_data["source_column"],
                    target_table=fk_data["target_table"],
                    target_column=fk_data["target_column"],
                    inference_method=fk_data["inference_method"],
                    confidence=fk_data["confidence"],
                    metadata=metadata,
                )
                counts["created"] += 1

        await self.session.commit()
        logger.info(f"FK sync completed: {counts}")
        return counts


# === Backwards-compatible functions (matching er_diagram_parser interface) ===

async def _load_fk_cache() -> Dict[str, List[Dict]]:
    """Load FK relationships into cache."""
    global _fk_cache

    if _fk_cache is not None:
        return _fk_cache

    _fk_cache = {}

    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)
            relationships = await service.get_all_relationships()

            for fk in relationships:
                table = fk.source_table
                if table not in _fk_cache:
                    _fk_cache[table] = []

                _fk_cache[table].append({
                    "column": fk.source_column,
                    "references_table": fk.target_table,
                    "references_column": fk.target_column,
                    "display_column": fk.display_column or "id",
                    "is_codes_reference": fk.is_codes_reference,
                    "confidence": fk.confidence,
                    "is_verified": fk.is_verified,
                    "metadata": fk.metadata_ or {},
                })

        logger.info(f"Loaded {sum(len(v) for v in _fk_cache.values())} FK relationships from DB")
    except Exception as e:
        logger.warning(f"Failed to load FK relationships from DB: {e}")
        _fk_cache = {}

    return _fk_cache


def parse_fk_relationships() -> Dict[str, List[Dict]]:
    """
    Parse FK relationships (backwards-compatible sync wrapper).

    Returns cached relationships or empty dict if not loaded.
    Use get_fk_relationships() for async version.
    """
    global _fk_cache
    if _fk_cache is None:
        # Return empty - caller should use async version
        logger.warning("FK cache not initialized. Use async get_fk_relationships() first.")
        return {}
    return _fk_cache


async def get_fk_relationships() -> Dict[str, List[Dict]]:
    """Get all FK relationships (async version)."""
    return await _load_fk_cache()


def get_fk_context_for_tables(table_names: List[str]) -> str:
    """
    Get FK relationship context for specific tables.

    This is a backwards-compatible sync function.
    For new code, use async version: get_fk_context_for_tables_async()
    """
    fk_rels = parse_fk_relationships()
    return _format_fk_context(fk_rels, table_names)


async def get_fk_context_for_tables_async(table_names: List[str]) -> str:
    """Get FK relationship context for specific tables (async version)."""
    fk_rels = await get_fk_relationships()
    return _format_fk_context(fk_rels, table_names)


def _format_fk_context(fk_rels: Dict[str, List[Dict]], table_names: List[str]) -> str:
    """Format FK relationships as context string."""
    relevant_fks: Dict[str, List[Dict]] = {}
    referenced_tables: set = set()

    for table_name in table_names:
        table_lower = table_name.lower()
        if table_lower in fk_rels:
            relevant_fks[table_lower] = fk_rels[table_lower]
            for fk in fk_rels[table_lower]:
                referenced_tables.add(fk["references_table"])

    if not relevant_fks:
        return ""

    lines = [
        "### Foreign Key 관계 (JOIN 가이드)",
        "",
    ]

    # Group by reference type
    codes_refs = []
    other_refs = []

    for table_name, fks in sorted(relevant_fks.items()):
        for fk in fks:
            ref_info = {
                "table": table_name,
                "column": fk["column"],
                "ref_table": fk["references_table"],
                "display_col": fk["display_column"],
            }
            if fk["is_codes_reference"]:
                codes_refs.append(ref_info)
            else:
                other_refs.append(ref_info)

    # Other table references
    if other_refs:
        lines.append("**테이블 참조 (일반 FK)**:")
        for ref in other_refs:
            lines.append(
                f"  - `{ref['table']}.{ref['column']}` → "
                f"`{ref['ref_table']}` 테이블 JOIN → `{ref['display_col']}` 표시"
            )
        lines.append("")

    # Codes table references
    if codes_refs:
        lines.append("**코드 테이블 참조 (codes FK)**:")
        for ref in codes_refs:
            category = _infer_category_from_column(ref["column"])
            lines.append(
                f"  - `{ref['table']}.{ref['column']}` → "
                f"`codes` 테이블 JOIN (카테고리: {category}) → `code_name` 표시"
            )
        lines.append("")

    # JOIN examples
    lines.extend([
        "### JOIN 패턴 예시",
        "```sql",
        "-- 일반 FK JOIN (예: resources 참조)",
        "SELECT p.project_name, r.name AS 영업담당자",
        "FROM projects p",
        "LEFT JOIN resources r ON p.sales_resource_id = r.id",
        "",
        "-- codes FK JOIN (예: 수주확도)",
        "SELECT p.project_name, c.code_name AS 수주확도",
        "FROM projects p",
        "LEFT JOIN codes c ON p.winning_rate_id = c.id",
        "",
        "-- Self-join (예: 상위 프로젝트)",
        "SELECT p.project_name, parent.project_name AS 상위프로젝트",
        "FROM projects p",
        "LEFT JOIN projects parent ON p.parent_project_id = parent.id",
        "```",
        "",
    ])

    # Referenced tables info
    if referenced_tables - set(table_names):
        additional_tables = referenced_tables - set(table_names)
        lines.append("**참조되는 추가 테이블** (JOIN 시 필요할 수 있음):")
        for t in sorted(additional_tables):
            lines.append(f"  - `{t}`")
        lines.append("")

    return "\n".join(lines)


def _infer_category_from_column(column_name: str) -> str:
    """Infer codes category from column name."""
    return CODES_CATEGORY_MAP.get(column_name, "코드")


def get_referenced_tables(table_names: List[str]) -> List[str]:
    """Get list of tables that are referenced by the given tables."""
    fk_rels = parse_fk_relationships()
    referenced = set()

    for table_name in table_names:
        table_lower = table_name.lower()
        if table_lower in fk_rels:
            for fk in fk_rels[table_lower]:
                ref_table = fk["references_table"]
                if ref_table != table_lower:
                    referenced.add(ref_table)

    return list(referenced)


async def get_referenced_tables_async(table_names: List[str]) -> List[str]:
    """Get list of tables that are referenced (async version)."""
    fk_rels = await get_fk_relationships()
    referenced = set()

    for table_name in table_names:
        table_lower = table_name.lower()
        if table_lower in fk_rels:
            for fk in fk_rels[table_lower]:
                ref_table = fk["references_table"]
                if ref_table != table_lower:
                    referenced.add(ref_table)

    return list(referenced)


def clear_cache() -> None:
    """Clear the cached FK relationship data."""
    global _fk_cache
    _fk_cache = None
    logger.info("FK relationship cache cleared")


# Backwards compatibility aliases
get_code_reference_for_tables = get_fk_context_for_tables
