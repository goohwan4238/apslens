"""
Database migration script for prompt management tables.
Run with: python -m scripts.migrate_prompts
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
    # Create prompts table
    """
    CREATE TABLE IF NOT EXISTS prompts (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        key VARCHAR(50) UNIQUE NOT NULL,
        name VARCHAR(100) NOT NULL,
        description TEXT,
        content TEXT NOT NULL,
        temperature FLOAT DEFAULT 0.0,
        is_active BOOLEAN DEFAULT TRUE,
        metadata JSONB DEFAULT '{}',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    )
    """,
    # Prompts indexes
    "CREATE INDEX IF NOT EXISTS idx_prompts_key ON prompts(key)",
    "CREATE INDEX IF NOT EXISTS idx_prompts_active ON prompts(is_active)",
    # Create prompt_history table
    """
    CREATE TABLE IF NOT EXISTS prompt_history (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        prompt_id UUID NOT NULL REFERENCES prompts(id) ON DELETE CASCADE,
        version INTEGER NOT NULL,
        content TEXT NOT NULL,
        temperature FLOAT NOT NULL,
        metadata JSONB DEFAULT '{}',
        change_reason VARCHAR(255),
        changed_by VARCHAR(100),
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        CONSTRAINT unique_prompt_version UNIQUE(prompt_id, version)
    )
    """,
    # Prompt history index
    "CREATE INDEX IF NOT EXISTS idx_prompt_history_prompt_id ON prompt_history(prompt_id)",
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
        print("Created tables: prompts, prompt_history")
    except Exception as e:
        print(f"Migration failed: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_migration())
