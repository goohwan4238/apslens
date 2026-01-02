"""
Database migration script to add target_id support to prompts table.
Enables target-specific prompts with fallback to global prompts.

Run with: python -m scripts.migrate_prompts_target
"""

import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from app.services.database import init_db, close_db, get_session


# SQL statements for adding target_id support to prompts
SQL_STATEMENTS = [
    # Add target_id column to prompts table
    """
    ALTER TABLE prompts
    ADD COLUMN IF NOT EXISTS target_id UUID REFERENCES target_databases(id) ON DELETE CASCADE
    """,
    # Create index on target_id
    "CREATE INDEX IF NOT EXISTS idx_prompts_target_id ON prompts(target_id)",
    # Drop the old unique constraint on key (if exists)
    """
    ALTER TABLE prompts
    DROP CONSTRAINT IF EXISTS prompts_key_key
    """,
    # Add new unique constraint on (key, target_id) combination
    # This allows same key for different targets (and NULL for global)
    """
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint WHERE conname = 'uq_prompts_key_target'
        ) THEN
            ALTER TABLE prompts
            ADD CONSTRAINT uq_prompts_key_target UNIQUE (key, target_id);
        END IF;
    END $$
    """,
]


async def run_migration():
    """Run the database migration."""
    print("Initializing database connection...")
    await init_db()

    try:
        print("Running migration: Add target_id to prompts table...")
        async with await get_session() as session:
            for i, sql in enumerate(SQL_STATEMENTS, 1):
                print(f"  Executing statement {i}/{len(SQL_STATEMENTS)}...")
                try:
                    await session.execute(text(sql))
                except Exception as e:
                    if "already exists" in str(e) or "does not exist" in str(e):
                        print(f"    Skipped (already applied or not applicable): {e}")
                    else:
                        raise
            await session.commit()
        print("\nMigration completed successfully!")
        print("Changes made:")
        print("  - Added target_id column to prompts table")
        print("  - Created index on prompts(target_id)")
        print("  - Replaced unique(key) with unique(key, target_id)")
        print("\nExisting prompts will have target_id = NULL (global prompts)")
        print("Target-specific prompts can now be created with target_id set to a target database ID")
    except Exception as e:
        print(f"Migration failed: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_migration())
