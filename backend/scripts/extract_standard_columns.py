"""
Extract standard column definitions from odv tables.

This script analyzes odv_* tables to identify standard column patterns,
including synonyms (from_item_id, to_item_id, etc.) and FK relationships.

Run with: python -m scripts.extract_standard_columns [--dry-run] [--target TARGET_NAME]
"""

import argparse
import asyncio
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text, select
from sqlalchemy.dialects.postgresql import insert
from app.services.database import init_db, close_db, get_session
from app.models.db_models import (
    TargetDatabaseModel,
    SchemaDescriptionModel,
    FKRelationshipModel,
    StandardColumnDefinitionModel,
)


# Prefix patterns for synonym detection
SYNONYM_PREFIXES = [
    'from_',
    'to_',
    'demand_',
    'mo_',
    'target_',
    'main_',
    'setup_',
    'capa_',
    'usage_per_',
    'flow_duration_',
    'res_',  # res_site_id -> site_id
]


def get_base_column(column_name: str) -> str:
    """Extract base column name from a potentially prefixed column.

    Examples:
        from_item_id -> item_id
        demand_site_id -> site_id
        main_res_id -> res_id
        usage_per_calendar_id -> calendar_id

    But NOT:
        res_id -> res_id (not id)
        setup_id -> setup_id (not id)
        bom_id -> bom_id (not id)
    """
    # Don't process if it's just "X_id" (base columns like res_id, bom_id)
    # We only want to strip prefixes for columns like "from_item_id" -> "item_id"

    for prefix in SYNONYM_PREFIXES:
        if column_name.startswith(prefix):
            base = column_name[len(prefix):]
            # Skip if base doesn't contain underscore (e.g., res_id -> "id" is wrong)
            # Base should be like "item_id", "site_id" not just "id"
            if '_' not in base:
                continue
            # Skip if base starts with underscore
            if base.startswith('_'):
                continue
            return base
    return column_name


def group_columns_by_base(columns: List[str]) -> Dict[str, List[str]]:
    """Group columns by their base column name.

    Returns:
        Dict mapping base_column -> [synonyms including base]
    """
    groups: Dict[str, Set[str]] = defaultdict(set)

    for col in columns:
        base = get_base_column(col)
        groups[base].add(col)

    # Convert to sorted lists
    return {base: sorted(list(cols)) for base, cols in groups.items()}


async def extract_standard_columns(
    target_name: str,
    dry_run: bool = False
) -> Dict[str, any]:
    """Extract standard column definitions from odv tables for a specific target.

    Args:
        target_name: Name of the target database (e.g., 'aleatorik')
        dry_run: If True, only show what would be done

    Returns:
        Dict with extraction statistics
    """
    stats = {
        'columns_found': 0,
        'standard_definitions': 0,
        'inserted': 0,
        'skipped': 0,
        'details': []
    }

    async with await get_session() as session:
        # Find target database
        result = await session.execute(
            select(TargetDatabaseModel).where(
                TargetDatabaseModel.name.ilike(f"%{target_name}%")
            )
        )
        target = result.scalar_one_or_none()

        if not target:
            print(f"ERROR: Target database '{target_name}' not found!")
            return stats

        print(f"Target: {target.name} (ID: {target.id})")

        # 1. Get all _id columns from odv tables with their descriptions
        result = await session.execute(text("""
            SELECT column_name, description, keywords
            FROM schema_descriptions
            WHERE table_name LIKE 'odv_%'
              AND column_name IS NOT NULL
              AND column_name LIKE '%_id'
            ORDER BY column_name
        """))

        column_data: Dict[str, Dict] = {}
        all_columns: List[str] = []

        for row in result:
            col_name = row[0]
            all_columns.append(col_name)
            if col_name not in column_data or row[1]:  # Prefer non-null description
                column_data[col_name] = {
                    'description': row[1],
                    'keywords': row[2] or []
                }

        stats['columns_found'] = len(set(all_columns))
        print(f"\nFound {stats['columns_found']} unique _id columns in odv tables")

        # 2. Get FK relationships for odv tables
        result = await session.execute(text("""
            SELECT DISTINCT source_column, target_table, target_column, display_column
            FROM fk_relationships
            WHERE source_table LIKE 'odv_%'
              AND source_column LIKE '%_id'
            ORDER BY source_column
        """))

        fk_data: Dict[str, Dict] = {}
        for row in result:
            col_name = row[0]
            # Prefer the most specific FK (base column > synonym)
            if col_name not in fk_data:
                fk_data[col_name] = {
                    'target_table': row[1],
                    'target_column': row[2],
                    'display_column': row[3]
                }

        print(f"Found {len(fk_data)} FK relationships")

        # 3. Group columns by base name to find synonyms
        grouped = group_columns_by_base(list(set(all_columns)))

        print(f"\nIdentified {len(grouped)} base column patterns:")

        # 4. Build standard column definitions
        definitions = []

        for base_col, synonyms in sorted(grouped.items()):
            # Get description from base column or first synonym with description
            desc = None
            keywords = []
            for col in [base_col] + synonyms:
                if col in column_data and column_data[col]['description']:
                    desc = column_data[col]['description']
                    keywords = column_data[col]['keywords']
                    break

            # Get FK from base column
            fk_info = fk_data.get(base_col, {})

            # Remove base column from synonyms list
            synonym_list = [s for s in synonyms if s != base_col]

            definition = {
                'target_id': target.id,
                'base_column': base_col,
                'synonyms': synonym_list,
                'description': desc,
                'keywords': keywords,
                'fk_target_table': fk_info.get('target_table'),
                'fk_target_column': fk_info.get('target_column'),
                'display_column': fk_info.get('display_column'),
                'is_active': True,
            }
            definitions.append(definition)

            # Log
            syn_str = f" (synonyms: {', '.join(synonym_list)})" if synonym_list else ""
            fk_str = f" -> {fk_info.get('target_table')}.{fk_info.get('target_column')}" if fk_info.get('target_table') else ""
            print(f"  {base_col}{syn_str}{fk_str}")
            stats['details'].append(f"{base_col}: {desc or 'No description'}{fk_str}")

        stats['standard_definitions'] = len(definitions)

        # 5. Insert into database
        if definitions:
            if dry_run:
                print(f"\n[DRY-RUN] Would insert {len(definitions)} standard column definitions")
                stats['inserted'] = len(definitions)
            else:
                for defn in definitions:
                    try:
                        stmt = insert(StandardColumnDefinitionModel).values(**defn)
                        stmt = stmt.on_conflict_do_update(
                            index_elements=['target_id', 'base_column'],
                            set_={
                                'synonyms': defn['synonyms'],
                                'description': defn['description'],
                                'keywords': defn['keywords'],
                                'fk_target_table': defn['fk_target_table'],
                                'fk_target_column': defn['fk_target_column'],
                                'display_column': defn['display_column'],
                                'is_active': True,
                            }
                        )
                        await session.execute(stmt)
                        stats['inserted'] += 1
                    except Exception as e:
                        stats['skipped'] += 1
                        print(f"  Error inserting {defn['base_column']}: {e}")

                await session.commit()
                print(f"\nInserted/Updated {stats['inserted']} standard column definitions")

    return stats


async def main(dry_run: bool = False, target_name: str = "aleatorik"):
    """Main function."""
    print("=" * 60)
    print("EXTRACT STANDARD COLUMN DEFINITIONS")
    print("=" * 60)
    print(f"Mode: {'DRY-RUN (no changes)' if dry_run else 'EXECUTE'}")
    print(f"Target: {target_name}")

    await init_db()

    try:
        stats = await extract_standard_columns(target_name, dry_run)

        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)
        print(f"Columns found: {stats['columns_found']}")
        print(f"Standard definitions: {stats['standard_definitions']}")
        print(f"Inserted/Updated: {stats['inserted']}")
        print(f"Skipped: {stats['skipped']}")

    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract standard column definitions from odv tables")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without executing")
    parser.add_argument("--target", default="aleatorik", help="Target database name (default: aleatorik)")
    args = parser.parse_args()

    asyncio.run(main(dry_run=args.dry_run, target_name=args.target))
