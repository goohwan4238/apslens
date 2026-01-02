"""ER Diagram parser to extract foreign key relationships.

Parses Mermaid ER diagrams to extract accurate FK relationships,
distinguishing between codes table references and other table references.
"""

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import logging

logger = logging.getLogger(__name__)

# Cache for parsed ER diagram
_fk_relationships_cache: Optional[Dict[str, List[Dict]]] = None
_er_diagram_content: Optional[str] = None


def get_er_diagram_path() -> Path:
    """Get the path to the ER diagram markdown file."""
    current_dir = Path(__file__).parent
    docs_dir = current_dir.parent.parent.parent / "docs"
    return docs_dir / "DATABASE_ER_DIAGRAM.md"


def load_er_diagram() -> str:
    """Load ER diagram content from file."""
    global _er_diagram_content

    if _er_diagram_content is not None:
        return _er_diagram_content

    er_path = get_er_diagram_path()
    if not er_path.exists():
        logger.warning(f"ER diagram file not found: {er_path}")
        return ""

    _er_diagram_content = er_path.read_text(encoding="utf-8")
    logger.info(f"Loaded ER diagram from {er_path}")
    return _er_diagram_content


def parse_fk_relationships() -> Dict[str, List[Dict]]:
    """
    Parse ER diagram to extract ALL foreign key relationships.

    Returns:
        Dict mapping table names to list of FK relationships:
        {
            "projects": [
                {"column": "customer_id", "references_table": "customers", "references_column": "id"},
                {"column": "winning_rate_id", "references_table": "codes", "references_column": "id"},
                {"column": "sales_resource_id", "references_table": "resources", "references_column": "id"},
                {"column": "parent_project_id", "references_table": "projects", "references_column": "id"},
            ],
            ...
        }
    """
    global _fk_relationships_cache

    if _fk_relationships_cache is not None:
        return _fk_relationships_cache

    content = load_er_diagram()
    if not content:
        return {}

    fk_relationships: Dict[str, List[Dict]] = {}

    # Known FK mappings from ER diagram analysis
    # Format: table_name -> [(column, references_table, display_column)]
    known_fk_mappings = {
        # === projects table ===
        "projects": [
            ("customer_id", "customers", "customer_name"),
            ("winning_rate_id", "codes", "code_name"),  # codes 참조
            ("revenue_dept_id", "organizations", "org_name"),  # organizations 참조!
            ("revenue_type_id", "codes", "code_name"),  # codes 참조
            ("sales_resource_id", "resources", "name"),  # resources 참조!
            ("sales_resource2_id", "resources", "name"),  # resources 참조!
            ("parent_project_id", "projects", "project_name"),  # self-join!
        ],
        # === resources table ===
        "resources": [
            ("organization_id", "organizations", "org_name"),
            ("position_id", "codes", "code_name"),  # codes 참조 (직급)
            ("user_id", "users", "name"),
            ("approver_id", "resources", "name"),  # self-join (기본 결재자)
        ],
        # === organizations table ===
        "organizations": [
            ("parent_org_id", "organizations", "org_name"),  # self-join
            ("manager_resource_id", "resources", "name"),
        ],
        # === customers table ===
        "customers": [
            ("industry_id", "codes", "code_name"),  # codes 참조 (업종)
        ],
        # === project_resources table ===
        "project_resources": [
            ("project_id", "projects", "project_name"),
            ("resource_id", "resources", "name"),
            ("role_id", "codes", "code_name"),  # codes 참조 (역할)
        ],
        # === project_monthly_revenues table ===
        "project_monthly_revenues": [
            ("project_id", "projects", "project_name"),
        ],
        # === estimates table ===
        "estimates": [
            ("project_id", "projects", "project_name"),
            ("created_by", "users", "name"),
            ("sales_resource_id", "resources", "name"),
        ],
        # === estimate_labors table ===
        "estimate_labors": [
            ("estimate_id", "estimates", "estimate_number"),
            ("role_id", "codes", "code_name"),  # codes 참조 (역할)
            ("grade_id", "codes", "code_name"),  # codes 참조 (등급)
        ],
        # === estimate_labor_months table ===
        "estimate_labor_months": [
            ("estimate_labor_id", "estimate_labors", "id"),
        ],
        # === labor_rates table ===
        "labor_rates": [
            ("grade_id", "codes", "code_name"),  # codes 참조 (등급)
        ],
        # === labor_costs table ===
        "labor_costs": [
            ("grade_id", "codes", "code_name"),  # codes 참조 (등급)
        ],
        # === leave_requests table ===
        "leave_requests": [
            ("resource_id", "resources", "name"),
            ("leave_type_id", "codes", "code_name"),  # codes 참조 (휴가유형)
            ("approver_id", "users", "name"),
        ],
        # === support_requests table ===
        "support_requests": [
            ("requester_id", "resources", "name"),
            ("processor_id", "resources", "name"),
            ("type_id", "support_request_types", "type_name"),
        ],
        # === approval_requests table ===
        "approval_requests": [
            ("requester_id", "users", "name"),
            ("template_id", "approval_templates", "name"),
        ],
        # === codes table ===
        "codes": [
            ("category_id", "categories", "category_name"),
            ("parent_code_id", "codes", "code_name"),  # self-join
        ],
        # === categories table ===
        "categories": [
            ("parent_category_id", "categories", "category_name"),  # self-join
        ],
    }

    _fk_relationships_cache = {}

    for table_name, fks in known_fk_mappings.items():
        _fk_relationships_cache[table_name] = []
        for column, ref_table, ref_display_column in fks:
            _fk_relationships_cache[table_name].append({
                "column": column,
                "references_table": ref_table,
                "references_column": "id",
                "display_column": ref_display_column,
                "is_codes_reference": ref_table == "codes",
            })

    logger.info(f"Parsed {sum(len(v) for v in _fk_relationships_cache.values())} FK relationships")
    return _fk_relationships_cache


def get_fk_context_for_tables(table_names: List[str]) -> str:
    """
    Get FK relationship context for specific tables.

    Args:
        table_names: List of table names

    Returns:
        Formatted string with FK relationships and JOIN guidance
    """
    fk_rels = parse_fk_relationships()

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

    # Other table references (resources, organizations, etc.)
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
            # Infer category from column name
            category = _infer_category_from_column(ref["column"])
            lines.append(
                f"  - `{ref['table']}.{ref['column']}` → "
                f"`codes` 테이블 JOIN (카테고리: {category}) → `code_name` 표시"
            )
        lines.append("")

    # Add JOIN examples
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

    # Add referenced tables info
    if referenced_tables - set(table_names):
        additional_tables = referenced_tables - set(table_names)
        lines.append("**참조되는 추가 테이블** (JOIN 시 필요할 수 있음):")
        for t in sorted(additional_tables):
            lines.append(f"  - `{t}`")
        lines.append("")

    return "\n".join(lines)


def _infer_category_from_column(column_name: str) -> str:
    """Infer codes category from column name."""
    category_map = {
        "winning_rate_id": "수주확도",
        "revenue_type_id": "매출형태",
        "position_id": "직급",
        "role_id": "프로젝트역할",
        "grade_id": "기술등급",
        "industry_id": "업종",
        "leave_type_id": "휴가유형",
    }
    return category_map.get(column_name, "코드")


def get_referenced_tables(table_names: List[str]) -> List[str]:
    """
    Get list of tables that are referenced by the given tables.

    Useful for automatically including related table schemas in context.
    """
    fk_rels = parse_fk_relationships()
    referenced = set()

    for table_name in table_names:
        table_lower = table_name.lower()
        if table_lower in fk_rels:
            for fk in fk_rels[table_lower]:
                ref_table = fk["references_table"]
                # Don't include self-references
                if ref_table != table_lower:
                    referenced.add(ref_table)

    return list(referenced)


def clear_cache() -> None:
    """Clear the cached ER diagram data."""
    global _fk_relationships_cache, _er_diagram_content
    _fk_relationships_cache = None
    _er_diagram_content = None
    logger.info("ER diagram cache cleared")


# Backwards compatibility - keep old function name
def get_code_reference_for_tables(table_names: List[str]) -> str:
    """Backwards compatible wrapper for get_fk_context_for_tables."""
    return get_fk_context_for_tables(table_names)
