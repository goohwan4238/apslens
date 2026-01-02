"""
Apply standard column definitions to out/rpt tables.

This script uses the standard_column_definitions table to fill in missing
schema_descriptions and fk_relationships for out/rpt tables.

Run with: python -m scripts.apply_standard_columns [--dry-run] [--target TARGET_NAME] [--output OUTPUT_FILE]
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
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


async def apply_standard_columns(
    target_name: str,
    dry_run: bool = False,
    output_file: Optional[str] = None
) -> Dict[str, any]:
    """Apply standard column definitions to out/rpt tables.

    Args:
        target_name: Name of the target database (e.g., 'aleatorik')
        dry_run: If True, only show what would be done

    Returns:
        Dict with application statistics
    """
    stats = {
        'standard_columns_loaded': 0,
        'out_rpt_columns_found': 0,
        'matched_columns': 0,
        'descriptions_added': 0,
        'descriptions_skipped': 0,
        'fks_added': 0,
        'fks_skipped': 0,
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

        # 1. Load standard column definitions
        result = await session.execute(
            select(StandardColumnDefinitionModel).where(
                StandardColumnDefinitionModel.target_id == target.id,
                StandardColumnDefinitionModel.is_active == True
            )
        )
        standard_columns = result.scalars().all()
        stats['standard_columns_loaded'] = len(standard_columns)

        print(f"\nLoaded {len(standard_columns)} standard column definitions")

        # Build lookup dict: column_name -> StandardColumnDefinition
        column_lookup: Dict[str, StandardColumnDefinitionModel] = {}
        for std_col in standard_columns:
            # Add base column
            column_lookup[std_col.base_column] = std_col
            # Add synonyms
            for syn in (std_col.synonyms or []):
                column_lookup[syn] = std_col

        print(f"Built lookup with {len(column_lookup)} column mappings")

        # 2. Get all _id columns from out/rpt tables
        result = await session.execute(text("""
            SELECT DISTINCT table_name, column_name
            FROM schema_descriptions
            WHERE (table_name LIKE 'out_%' OR table_name LIKE 'rpt_%')
              AND column_name IS NOT NULL
              AND column_name LIKE '%_id'
            ORDER BY table_name, column_name
        """))

        out_rpt_columns: List[Tuple[str, str]] = []
        for row in result:
            out_rpt_columns.append((row[0], row[1]))

        stats['out_rpt_columns_found'] = len(out_rpt_columns)
        print(f"Found {len(out_rpt_columns)} _id columns in out/rpt tables")

        # 3. Get existing schema descriptions (with description)
        result = await session.execute(text("""
            SELECT table_name, column_name, description
            FROM schema_descriptions
            WHERE (table_name LIKE 'out_%' OR table_name LIKE 'rpt_%')
              AND column_name IS NOT NULL
              AND column_name LIKE '%_id'
              AND description IS NOT NULL
              AND description != ''
        """))
        existing_descriptions: Set[Tuple[str, str]] = set()
        for row in result:
            existing_descriptions.add((row[0], row[1]))

        print(f"Found {len(existing_descriptions)} existing descriptions")

        # 4. Get existing FK relationships
        result = await session.execute(text("""
            SELECT source_table, source_column, target_table, target_column
            FROM fk_relationships
            WHERE (source_table LIKE 'out_%' OR source_table LIKE 'rpt_%')
              AND source_column LIKE '%_id'
        """))
        existing_fks: Set[Tuple[str, str]] = set()
        for row in result:
            existing_fks.add((row[0], row[1]))

        print(f"Found {len(existing_fks)} existing FK relationships")

        # 5. Process each out/rpt column
        descriptions_to_add = []
        fks_to_add = []

        for table_name, column_name in out_rpt_columns:
            if column_name not in column_lookup:
                continue

            stats['matched_columns'] += 1
            std_col = column_lookup[column_name]

            # Check if description is missing
            if (table_name, column_name) not in existing_descriptions:
                if std_col.description:
                    descriptions_to_add.append({
                        'table_name': table_name,
                        'column_name': column_name,
                        'description': std_col.description,
                        'keywords': std_col.keywords or [],
                    })

            # Check if FK is missing
            if (table_name, column_name) not in existing_fks:
                if std_col.fk_target_table and std_col.fk_target_column:
                    fks_to_add.append({
                        'source_table': table_name,
                        'source_column': column_name,
                        'target_table': std_col.fk_target_table,
                        'target_column': std_col.fk_target_column,
                        'display_column': std_col.display_column,
                    })

        print(f"\nMatched {stats['matched_columns']} columns with standard definitions")
        print(f"Descriptions to add: {len(descriptions_to_add)}")
        print(f"FK relationships to add: {len(fks_to_add)}")

        # 6. Apply changes
        if dry_run:
            print("\n[DRY-RUN] Would add the following:")

            if descriptions_to_add:
                print("\n  DESCRIPTIONS:")
                for desc in descriptions_to_add[:20]:  # Show first 20
                    print(f"    {desc['table_name']}.{desc['column_name']}: {desc['description'][:50]}...")
                if len(descriptions_to_add) > 20:
                    print(f"    ... and {len(descriptions_to_add) - 20} more")

            if fks_to_add:
                print("\n  FK RELATIONSHIPS:")
                for fk in fks_to_add[:20]:  # Show first 20
                    print(f"    {fk['source_table']}.{fk['source_column']} -> {fk['target_table']}.{fk['target_column']}")
                if len(fks_to_add) > 20:
                    print(f"    ... and {len(fks_to_add) - 20} more")

            stats['descriptions_added'] = len(descriptions_to_add)
            stats['fks_added'] = len(fks_to_add)

            # Write to output file if specified
            if output_file:
                output_data = {
                    'timestamp': datetime.now().isoformat(),
                    'target': target_name,
                    'mode': 'dry-run',
                    'summary': {
                        'standard_columns_loaded': stats['standard_columns_loaded'],
                        'out_rpt_columns_found': stats['out_rpt_columns_found'],
                        'matched_columns': stats['matched_columns'],
                        'descriptions_to_add': len(descriptions_to_add),
                        'fks_to_add': len(fks_to_add),
                    },
                    'descriptions_to_add': descriptions_to_add,
                    'fks_to_add': fks_to_add,
                }
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(output_data, f, ensure_ascii=False, indent=2)
                print(f"\n[DRY-RUN] Output saved to: {output_file}")

        else:
            # Apply descriptions
            for desc in descriptions_to_add:
                try:
                    # Update existing row's description and keywords
                    await session.execute(text("""
                        UPDATE schema_descriptions
                        SET description = :description,
                            keywords = :keywords,
                            updated_at = NOW()
                        WHERE table_name = :table_name
                          AND column_name = :column_name
                          AND (description IS NULL OR description = '')
                    """), {
                        'table_name': desc['table_name'],
                        'column_name': desc['column_name'],
                        'description': desc['description'],
                        'keywords': desc['keywords'],
                    })
                    stats['descriptions_added'] += 1
                except Exception as e:
                    stats['descriptions_skipped'] += 1
                    print(f"  Error updating description for {desc['table_name']}.{desc['column_name']}: {e}")

            # Apply FKs
            for fk in fks_to_add:
                try:
                    stmt = insert(FKRelationshipModel).values(**fk)
                    stmt = stmt.on_conflict_do_nothing(
                        index_elements=['source_table', 'source_column', 'target_table', 'target_column']
                    )
                    result = await session.execute(stmt)
                    if result.rowcount > 0:
                        stats['fks_added'] += 1
                    else:
                        stats['fks_skipped'] += 1
                except Exception as e:
                    stats['fks_skipped'] += 1
                    print(f"  Error adding FK for {fk['source_table']}.{fk['source_column']}: {e}")

            await session.commit()
            print(f"\nApplied {stats['descriptions_added']} descriptions and {stats['fks_added']} FK relationships")

        # Log some details
        stats['details'] = [
            f"Descriptions added: {stats['descriptions_added']}",
            f"FK relationships added: {stats['fks_added']}",
        ]

    return stats


async def main(dry_run: bool = False, target_name: str = "aleatorik", output_file: Optional[str] = None):
    """Main function."""
    print("=" * 60)
    print("APPLY STANDARD COLUMN DEFINITIONS TO OUT/RPT TABLES")
    print("=" * 60)
    print(f"Mode: {'DRY-RUN (no changes)' if dry_run else 'EXECUTE'}")
    print(f"Target: {target_name}")
    if output_file:
        print(f"Output file: {output_file}")

    await init_db()

    try:
        stats = await apply_standard_columns(target_name, dry_run, output_file)

        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)
        print(f"Standard columns loaded: {stats['standard_columns_loaded']}")
        print(f"Out/Rpt columns found: {stats['out_rpt_columns_found']}")
        print(f"Matched columns: {stats['matched_columns']}")
        print(f"Descriptions added: {stats['descriptions_added']}")
        print(f"Descriptions skipped: {stats['descriptions_skipped']}")
        print(f"FK relationships added: {stats['fks_added']}")
        print(f"FK relationships skipped: {stats['fks_skipped']}")

    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Apply standard column definitions to out/rpt tables")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without executing")
    parser.add_argument("--target", default="aleatorik", help="Target database name (default: aleatorik)")
    parser.add_argument("--output", "-o", help="Output file for dry-run results (JSON format)")
    args = parser.parse_args()

    asyncio.run(main(dry_run=args.dry_run, target_name=args.target, output_file=args.output))
