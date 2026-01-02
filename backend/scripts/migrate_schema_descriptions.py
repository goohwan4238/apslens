"""
Database migration script for schema_descriptions table.
Run with: python -m scripts.migrate_schema_descriptions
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
    # Create schema_descriptions table
    """
    CREATE TABLE IF NOT EXISTS schema_descriptions (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        table_name VARCHAR(100) NOT NULL,
        column_name VARCHAR(100),
        description TEXT NOT NULL,
        keywords JSONB DEFAULT '[]',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        CONSTRAINT unique_table_column UNIQUE(table_name, column_name)
    )
    """,
    # Indexes for efficient queries
    "CREATE INDEX IF NOT EXISTS idx_schema_desc_table ON schema_descriptions(table_name)",
    "CREATE INDEX IF NOT EXISTS idx_schema_desc_table_column ON schema_descriptions(table_name, column_name)",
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
        print("Created table: schema_descriptions")
    except Exception as e:
        print(f"Migration failed: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_migration())
