"""
Database migration script for keyword mapping tables.
Run with: python -m scripts.migrate_keyword_mappings
"""

import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from app.services.database import init_db, close_db, get_session


# SQL statements must be executed individually (asyncpg limitation)
SQL_STATEMENTS = [
    # Create keyword_mappings table
    """
    CREATE TABLE IF NOT EXISTS keyword_mappings (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        canonical_keyword VARCHAR(100) UNIQUE NOT NULL,
        synonyms JSONB DEFAULT '[]',
        mapped_tables JSONB DEFAULT '[]',
        priority INTEGER DEFAULT 10,
        description TEXT,
        is_active BOOLEAN DEFAULT TRUE,
        metadata JSONB DEFAULT '{}',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    )
    """,
    # Keyword mappings indexes
    "CREATE INDEX IF NOT EXISTS idx_keyword_mappings_canonical ON keyword_mappings(canonical_keyword)",
    "CREATE INDEX IF NOT EXISTS idx_keyword_mappings_active ON keyword_mappings(is_active)",
    "CREATE INDEX IF NOT EXISTS idx_keyword_mappings_priority ON keyword_mappings(priority DESC)",
    # Create keyword_mapping_history table
    """
    CREATE TABLE IF NOT EXISTS keyword_mapping_history (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        keyword_mapping_id UUID NOT NULL REFERENCES keyword_mappings(id) ON DELETE CASCADE,
        version INTEGER NOT NULL,
        synonyms JSONB DEFAULT '[]',
        mapped_tables JSONB DEFAULT '[]',
        priority INTEGER NOT NULL,
        change_reason VARCHAR(255),
        changed_by VARCHAR(100),
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        CONSTRAINT unique_keyword_mapping_version UNIQUE(keyword_mapping_id, version)
    )
    """,
    # Keyword mapping history index
    "CREATE INDEX IF NOT EXISTS idx_keyword_mapping_history_mapping_id ON keyword_mapping_history(keyword_mapping_id)",
]


async def run_migration():
    """Run the database migration."""
    print("Initializing database connection...")
    await init_db()

    try:
        print("Running migration...")
        async with await get_session() as session:
            for i, sql in enumerate(SQL_STATEMENTS, 1):
                print(f"  Executing statement {i}/{len(SQL_STATEMENTS)}...")
                await session.execute(text(sql))
            await session.commit()
        print("Migration completed successfully!")
        print("Created tables: keyword_mappings, keyword_mapping_history")
    except Exception as e:
        print(f"Migration failed: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_migration())
