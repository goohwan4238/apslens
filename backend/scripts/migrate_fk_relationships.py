"""
Database migration script for fk_relationships table.
Run with: python -m scripts.migrate_fk_relationships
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
    # Create fk_relationships table
    """
    CREATE TABLE IF NOT EXISTS fk_relationships (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        source_table VARCHAR(100) NOT NULL,
        source_column VARCHAR(100) NOT NULL,
        target_table VARCHAR(100) NOT NULL,
        target_column VARCHAR(100) NOT NULL DEFAULT 'id',
        display_column VARCHAR(100),
        inference_method VARCHAR(50) NOT NULL DEFAULT 'manual',
        confidence FLOAT DEFAULT 1.0,
        is_verified BOOLEAN DEFAULT FALSE,
        is_active BOOLEAN DEFAULT TRUE,
        metadata JSONB DEFAULT '{}',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        CONSTRAINT unique_fk_source UNIQUE(source_table, source_column)
    )
    """,
    # Indexes for efficient queries
    "CREATE INDEX IF NOT EXISTS idx_fk_source_table ON fk_relationships(source_table)",
    "CREATE INDEX IF NOT EXISTS idx_fk_target_table ON fk_relationships(target_table)",
    "CREATE INDEX IF NOT EXISTS idx_fk_verified ON fk_relationships(is_verified)",
    "CREATE INDEX IF NOT EXISTS idx_fk_active ON fk_relationships(is_active)",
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
        print("Created table: fk_relationships")
    except Exception as e:
        print(f"Migration failed: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_migration())
