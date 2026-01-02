"""
Script to synchronize schema descriptions and FK relationships across table prefixes.

Synchronization rules:
1. Schema Descriptions:
   - cfg <-> odv: Same base table name + column name -> copy description
   - cfg/odv -> out/rpt: Same column name -> copy description (only if column exists in target DB)

2. FK Relationships:
   - cfg <-> odv: Copy with target prefix conversion
   - cfg/odv -> out/rpt: Copy with target always odv_* (only if column exists in target DB)

Run with:
    python -m scripts.sync_schema_metadata --dry-run  # Preview changes
    python -m scripts.sync_schema_metadata            # Execute sync
"""

import asyncio
import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from uuid import UUID as PyUUID

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text, select
from sqlalchemy.dialects.postgresql import insert
from app.services.database import init_db, close_db, get_session, get_target_session
from app.models.db_models import SchemaDescriptionModel, FKRelationshipModel


PREFIXES = ['cfg', 'odv', 'out', 'rpt']


def get_prefix(table_name: str) -> Optional[str]:
    """Extract prefix from table name."""
    for prefix in PREFIXES:
        if table_name.startswith(f'{prefix}_'):
            return prefix
    return None


def get_base_name(table_name: str) -> Optional[str]:
    """Extract base name without prefix."""
    prefix = get_prefix(table_name)
    if prefix:
        return table_name[len(prefix) + 1:]
    return None


def convert_target_prefix(target_table: str, source_prefix: str) -> str:
    """Convert FK target table prefix based on source prefix.

    Rules:
    - cfg source -> cfg target
    - odv source -> odv target
    - out source -> odv target
    - rpt source -> odv target
    """
    target_prefix = get_prefix(target_table)
    target_base = get_base_name(target_table)

    if not target_prefix or not target_base:
        return target_table

    # Determine new prefix based on source
    if source_prefix == 'cfg':
        new_prefix = 'cfg'
    elif source_prefix == 'odv':
        new_prefix = 'odv'
    else:  # out, rpt
        new_prefix = 'odv'

    return f'{new_prefix}_{target_base}'


class SyncStats:
    """Track sync statistics."""

    def __init__(self):
        self.descriptions_added = 0
        self.descriptions_skipped = 0
        self.fks_added = 0
        self.fks_skipped = 0
        self.details: List[str] = []

    def add_detail(self, msg: str):
        self.details.append(msg)

    def print_summary(self):
        print("\n" + "=" * 60)
        print("SYNC SUMMARY")
        print("=" * 60)
        print(f"\nSchema Descriptions:")
        print(f"  Added: {self.descriptions_added}")
        print(f"  Skipped (already exists or column not in DB): {self.descriptions_skipped}")
        print(f"\nFK Relationships:")
        print(f"  Added: {self.fks_added}")
        print(f"  Skipped (already exists or column not in DB): {self.fks_skipped}")

        if self.details:
            print("\n" + "-" * 60)
            print("Details:")
            for detail in self.details[:50]:  # Limit to first 50
                print(f"  {detail}")
            if len(self.details) > 50:
                print(f"  ... and {len(self.details) - 50} more")


async def load_actual_schema(skip_verification: bool = False) -> Dict[str, Set[str]]:
    """Load actual table columns from target database.

    Args:
        skip_verification: If True, skip loading schema (for cfg<->odv sync only)

    Returns:
        Dict mapping table_name -> set of column_names
    """
    if skip_verification:
        print("\nSkipping actual schema verification (cfg<->odv have identical structure)")
        return {}

    print("\nLoading actual schema from target database...")

    schema_info: Dict[str, Set[str]] = {}

    try:
        async with await get_target_session() as session:
            result = await session.execute(text('''
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND (table_name LIKE 'cfg_%'
                       OR table_name LIKE 'odv_%'
                       OR table_name LIKE 'out_%'
                       OR table_name LIKE 'rpt_%')
                ORDER BY table_name, ordinal_position
            '''))
            rows = result.fetchall()

            for table_name, column_name in rows:
                if table_name not in schema_info:
                    schema_info[table_name] = set()
                schema_info[table_name].add(column_name)

        table_count = len(schema_info)
        col_count = sum(len(cols) for cols in schema_info.values())
        print(f"   Loaded {table_count} tables with {col_count} columns")

        if table_count == 0:
            print("   WARNING: No tables found. Falling back to cfg<->odv sync only.")

    except Exception as e:
        print(f"   WARNING: Failed to load schema: {e}")
        print("   Falling back to cfg<->odv sync only.")

    return schema_info


async def sync_descriptions(session, dry_run: bool, stats: SyncStats, actual_schema: Dict[str, Set[str]]):
    """Synchronize schema descriptions across prefixes."""
    print("\n" + "=" * 60)
    print("SYNCING SCHEMA DESCRIPTIONS")
    print("=" * 60)

    # Load all descriptions
    result = await session.execute(text('''
        SELECT id, target_id, table_name, column_name, description, keywords
        FROM schema_descriptions
        WHERE table_name LIKE 'cfg_%'
           OR table_name LIKE 'odv_%'
           OR table_name LIKE 'out_%'
           OR table_name LIKE 'rpt_%'
    '''))
    rows = result.fetchall()

    # Group by prefix -> base_name -> column_name
    descs: Dict[str, Dict[str, Dict[str, dict]]] = {p: {} for p in PREFIXES}
    existing_keys: Set[Tuple[str, Optional[str]]] = set()

    for row in rows:
        id_, target_id, table_name, column_name, description, keywords = row
        prefix = get_prefix(table_name)
        base_name = get_base_name(table_name)

        if not prefix or not base_name:
            continue

        if base_name not in descs[prefix]:
            descs[prefix][base_name] = {}

        col_key = column_name if column_name else '__table__'
        descs[prefix][base_name][col_key] = {
            'target_id': target_id,
            'description': description,
            'keywords': keywords or []
        }
        existing_keys.add((table_name, column_name))

    # Part 1: cfg <-> odv sync (same base table + column)
    # cfg and odv have identical structure, so no schema verification needed
    print("\n1. cfg <-> odv sync (by base table + column)...")

    cfg_bases = set(descs['cfg'].keys())
    odv_bases = set(descs['odv'].keys())
    common_bases = cfg_bases & odv_bases

    to_insert = []

    for base_name in common_bases:
        cfg_cols = descs['cfg'].get(base_name, {})
        odv_cols = descs['odv'].get(base_name, {})

        # cfg -> odv (cfg and odv have same structure, no verification needed)
        for col_key, data in cfg_cols.items():
            if col_key not in odv_cols:
                new_table = f'odv_{base_name}'
                col_name = col_key if col_key != '__table__' else None

                if (new_table, col_name) not in existing_keys:
                    to_insert.append({
                        'target_id': data['target_id'],
                        'table_name': new_table,
                        'column_name': col_name,
                        'description': data['description'],
                        'keywords': data['keywords']
                    })
                    stats.add_detail(f"DESC: cfg_{base_name}.{col_key} -> {new_table}.{col_key}")

        # odv -> cfg
        for col_key, data in odv_cols.items():
            if col_key not in cfg_cols:
                new_table = f'cfg_{base_name}'
                col_name = col_key if col_key != '__table__' else None

                if (new_table, col_name) not in existing_keys:
                    to_insert.append({
                        'target_id': data['target_id'],
                        'table_name': new_table,
                        'column_name': col_name,
                        'description': data['description'],
                        'keywords': data['keywords']
                    })
                    stats.add_detail(f"DESC: odv_{base_name}.{col_key} -> {new_table}.{col_key}")

    print(f"   cfg <-> odv: {len(to_insert)} descriptions to sync")

    # Part 2: cfg/odv -> out/rpt sync (by column name, only if column exists)
    print("\n2. cfg/odv -> out/rpt sync (by column name, verified against actual schema)...")

    out_rpt_to_add = 0

    if not actual_schema:
        print("   SKIPPED: No actual schema available for verification")
    else:
        # Build column -> description mapping from cfg/odv
        col_descs: Dict[str, dict] = {}
        for prefix in ['cfg', 'odv']:
            for base_name, cols in descs[prefix].items():
                for col_key, data in cols.items():
                    if col_key != '__table__' and col_key not in col_descs:
                        col_descs[col_key] = data

        # Find out/rpt tables and add descriptions for columns that actually exist
        for prefix in ['out', 'rpt']:
            # Get all tables with this prefix from actual schema
            prefix_tables = [t for t in actual_schema.keys() if t.startswith(f'{prefix}_')]

            for table_name in prefix_tables:
                actual_cols = actual_schema[table_name]

                for col_name in actual_cols:
                    # Check if we have a description for this column from cfg/odv
                    if col_name in col_descs:
                        if (table_name, col_name) not in existing_keys:
                            data = col_descs[col_name]
                            to_insert.append({
                                'target_id': data['target_id'],
                                'table_name': table_name,
                                'column_name': col_name,
                                'description': data['description'],
                                'keywords': data['keywords']
                            })
                            out_rpt_to_add += 1
                            existing_keys.add((table_name, col_name))

        print(f"   cfg/odv -> out/rpt: {out_rpt_to_add} descriptions to add (verified)")

    # Execute inserts
    if to_insert:
        if dry_run:
            print(f"\n   [DRY-RUN] Would insert {len(to_insert)} descriptions")
            stats.descriptions_added = len(to_insert)
        else:
            for item in to_insert:
                try:
                    stmt = insert(SchemaDescriptionModel).values(
                        target_id=item['target_id'],
                        table_name=item['table_name'],
                        column_name=item['column_name'],
                        description=item['description'],
                        keywords=item['keywords']
                    ).on_conflict_do_nothing()
                    await session.execute(stmt)
                    stats.descriptions_added += 1
                except Exception as e:
                    stats.descriptions_skipped += 1
                    print(f"   Error inserting {item['table_name']}.{item['column_name']}: {e}")

            print(f"\n   Inserted {stats.descriptions_added} descriptions")
    else:
        print("\n   No descriptions to sync")


async def sync_fk_relationships(session, dry_run: bool, stats: SyncStats, actual_schema: Dict[str, Set[str]]):
    """Synchronize FK relationships across prefixes."""
    print("\n" + "=" * 60)
    print("SYNCING FK RELATIONSHIPS")
    print("=" * 60)

    # Load all FKs
    result = await session.execute(text('''
        SELECT id, target_id, source_table, source_column, target_table, target_column,
               display_column, inference_method, confidence, is_verified, is_active, metadata
        FROM fk_relationships
        WHERE source_table LIKE 'cfg_%'
           OR source_table LIKE 'odv_%'
           OR source_table LIKE 'out_%'
           OR source_table LIKE 'rpt_%'
    '''))
    rows = result.fetchall()

    # Group by prefix -> base_name -> source_column
    fks: Dict[str, Dict[str, Dict[str, dict]]] = {p: {} for p in PREFIXES}
    existing_keys: Set[Tuple[str, str, str, str]] = set()

    for row in rows:
        (id_, target_id, source_table, source_column, target_table, target_column,
         display_column, inference_method, confidence, is_verified, is_active, metadata) = row

        prefix = get_prefix(source_table)
        base_name = get_base_name(source_table)

        if not prefix or not base_name:
            continue

        if base_name not in fks[prefix]:
            fks[prefix][base_name] = {}

        fks[prefix][base_name][source_column] = {
            'target_id': target_id,
            'target_table': target_table,
            'target_column': target_column,
            'display_column': display_column,
            'inference_method': inference_method,
            'confidence': confidence,
            'is_verified': is_verified,
            'is_active': is_active,
            'metadata': metadata or {}
        }
        existing_keys.add((source_table, source_column, target_table, target_column))

    to_insert = []

    # Part 1: cfg <-> odv sync (no schema verification needed - same structure)
    print("\n1. cfg <-> odv FK sync...")

    cfg_bases = set(fks['cfg'].keys())
    odv_bases = set(fks['odv'].keys())
    common_bases = cfg_bases & odv_bases

    for base_name in common_bases:
        cfg_cols = fks['cfg'].get(base_name, {})
        odv_cols = fks['odv'].get(base_name, {})

        # cfg -> odv
        for src_col, data in cfg_cols.items():
            if src_col not in odv_cols:
                new_source = f'odv_{base_name}'
                new_target = convert_target_prefix(data['target_table'], 'odv')

                if (new_source, src_col, new_target, data['target_column']) not in existing_keys:
                    to_insert.append({
                        'target_id': data['target_id'],
                        'source_table': new_source,
                        'source_column': src_col,
                        'target_table': new_target,
                        'target_column': data['target_column'],
                        'display_column': data['display_column'],
                        'inference_method': 'synced_from_cfg',
                        'confidence': data['confidence'],
                        'is_verified': data['is_verified'],
                        'is_active': data['is_active'],
                        'metadata_': {**data['metadata'], 'synced_from': f'cfg_{base_name}'}
                    })
                    stats.add_detail(f"FK: {new_source}.{src_col} -> {new_target}.{data['target_column']}")

        # odv -> cfg
        for src_col, data in odv_cols.items():
            if src_col not in cfg_cols:
                new_source = f'cfg_{base_name}'
                new_target = convert_target_prefix(data['target_table'], 'cfg')

                if (new_source, src_col, new_target, data['target_column']) not in existing_keys:
                    to_insert.append({
                        'target_id': data['target_id'],
                        'source_table': new_source,
                        'source_column': src_col,
                        'target_table': new_target,
                        'target_column': data['target_column'],
                        'display_column': data['display_column'],
                        'inference_method': 'synced_from_odv',
                        'confidence': data['confidence'],
                        'is_verified': data['is_verified'],
                        'is_active': data['is_active'],
                        'metadata_': {**data['metadata'], 'synced_from': f'odv_{base_name}'}
                    })
                    stats.add_detail(f"FK: {new_source}.{src_col} -> {new_target}.{data['target_column']}")

    cfg_odv_sync = len(to_insert)
    print(f"   cfg <-> odv: {cfg_odv_sync} FKs to sync")

    # Part 2: cfg/odv -> out/rpt sync (by column name, only if column exists)
    print("\n2. cfg/odv -> out/rpt FK sync (verified against actual schema)...")

    out_rpt_count = 0

    if not actual_schema:
        print("   SKIPPED: No actual schema available for verification")
    else:
        # Build column -> FK mapping from cfg/odv
        col_fks: Dict[str, dict] = {}
        for prefix in ['cfg', 'odv']:
            for base_name, cols in fks[prefix].items():
                for src_col, data in cols.items():
                    if src_col not in col_fks:
                        col_fks[src_col] = data

        # Find out/rpt tables and add FKs for columns that actually exist
        for prefix in ['out', 'rpt']:
            prefix_tables = [t for t in actual_schema.keys() if t.startswith(f'{prefix}_')]

            for table_name in prefix_tables:
                actual_cols = actual_schema[table_name]
                base_name = get_base_name(table_name)

                # Get existing FK columns for this table
                existing_fk_cols = set(fks[prefix].get(base_name, {}).keys()) if base_name else set()

                for col_name in actual_cols:
                    # Check if we have an FK for this column from cfg/odv
                    if col_name in col_fks and col_name not in existing_fk_cols:
                        data = col_fks[col_name]
                        new_target = convert_target_prefix(data['target_table'], prefix)  # Will be odv_*

                        if (table_name, col_name, new_target, data['target_column']) not in existing_keys:
                            to_insert.append({
                                'target_id': data['target_id'],
                                'source_table': table_name,
                                'source_column': col_name,
                                'target_table': new_target,
                                'target_column': data['target_column'],
                                'display_column': data['display_column'],
                                'inference_method': 'synced_from_cfg_odv',
                                'confidence': data['confidence'],
                                'is_verified': False,  # New FKs need verification
                                'is_active': data['is_active'],
                                'metadata_': {**data['metadata'], 'synced_to_prefix': prefix}
                            })
                            out_rpt_count += 1
                            existing_keys.add((table_name, col_name, new_target, data['target_column']))

        print(f"   cfg/odv -> out/rpt: {out_rpt_count} FKs to add (verified)")

    # Execute inserts
    if to_insert:
        if dry_run:
            print(f"\n   [DRY-RUN] Would insert {len(to_insert)} FK relationships")
            stats.fks_added = len(to_insert)
        else:
            for item in to_insert:
                try:
                    stmt = insert(FKRelationshipModel).values(**item).on_conflict_do_nothing()
                    await session.execute(stmt)
                    stats.fks_added += 1
                except Exception as e:
                    stats.fks_skipped += 1
                    print(f"   Error inserting FK {item['source_table']}.{item['source_column']}: {e}")

            print(f"\n   Inserted {stats.fks_added} FK relationships")
    else:
        print("\n   No FK relationships to sync")


async def main(dry_run: bool = False, cfg_odv_only: bool = False):
    """Main sync function.

    Args:
        dry_run: Preview changes without executing
        cfg_odv_only: Only sync cfg<->odv, skip out/rpt sync
    """
    print("=" * 60)
    print("SCHEMA METADATA SYNC")
    print("=" * 60)
    print(f"Mode: {'DRY-RUN (no changes)' if dry_run else 'EXECUTE'}")
    if cfg_odv_only:
        print("Scope: cfg <-> odv only (skipping out/rpt)")

    await init_db()
    stats = SyncStats()

    try:
        # Load actual schema from target database (skip if cfg_odv_only)
        actual_schema = await load_actual_schema(skip_verification=cfg_odv_only)

        async with await get_session() as session:
            # Sync schema descriptions
            await sync_descriptions(session, dry_run, stats, actual_schema)

            # Sync FK relationships
            await sync_fk_relationships(session, dry_run, stats, actual_schema)

            if not dry_run:
                await session.commit()
                print("\n   Changes committed to database.")

        stats.print_summary()

    except Exception as e:
        print(f"\nError: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync schema descriptions and FK relationships")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without executing")
    parser.add_argument("--cfg-odv-only", action="store_true",
                        help="Only sync cfg<->odv (skip out/rpt, no schema verification needed)")
    args = parser.parse_args()

    asyncio.run(main(dry_run=args.dry_run, cfg_odv_only=args.cfg_odv_only))
