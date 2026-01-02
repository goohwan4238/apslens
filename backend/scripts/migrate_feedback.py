"""
Database migration script for feedback and query history tables.
Run with: python -m scripts.migrate_feedback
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
    # Enable pgvector extension (if available)
    """
    CREATE EXTENSION IF NOT EXISTS vector
    """,
    # Create query_history table
    """
    CREATE TABLE IF NOT EXISTS query_history (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        session_id VARCHAR(100),
        user_query TEXT NOT NULL,
        generated_sql TEXT NOT NULL,
        execution_success BOOLEAN DEFAULT FALSE,
        result_count INTEGER DEFAULT 0,
        execution_time_ms INTEGER DEFAULT 0,
        llm_score FLOAT DEFAULT 0.0,
        is_golden BOOLEAN DEFAULT FALSE,
        error_message TEXT,
        query_embedding vector(1536),
        metadata JSONB DEFAULT '{}',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    )
    """,
    # Query history indexes
    "CREATE INDEX IF NOT EXISTS idx_query_history_session ON query_history(session_id)",
    "CREATE INDEX IF NOT EXISTS idx_query_history_golden ON query_history(is_golden)",
    "CREATE INDEX IF NOT EXISTS idx_query_history_created ON query_history(created_at DESC)",
    # Create user_feedback table
    """
    CREATE TABLE IF NOT EXISTS user_feedback (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        query_history_id UUID NOT NULL REFERENCES query_history(id) ON DELETE CASCADE,
        rating INTEGER CHECK (rating >= 1 AND rating <= 5),
        is_correct BOOLEAN DEFAULT TRUE,
        feedback_type VARCHAR(50),
        comment TEXT,
        corrected_sql TEXT,
        correction_reason TEXT,
        detailed_scores JSONB DEFAULT '{}',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    )
    """,
    # Feedback indexes
    "CREATE INDEX IF NOT EXISTS idx_user_feedback_query ON user_feedback(query_history_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_feedback_rating ON user_feedback(rating)",
]


async def run_migration():
    """Run the database migration."""
    print("Initializing database connection...")
    await init_db()

    try:
        print("Running Phase 3 migration (feedback & query history)...")
        async with await get_session() as session:
            for i, sql in enumerate(SQL_STATEMENTS, 1):
                try:
                    print(f"  Executing statement {i}/{len(SQL_STATEMENTS)}...")
                    await session.execute(text(sql))
                except Exception as e:
                    # pgvector might not be installed, continue anyway
                    if "vector" in str(e).lower():
                        print(f"  Warning: pgvector not available, skipping embedding support")
                    else:
                        raise
            await session.commit()
        print("Migration completed successfully!")
        print("Created tables: query_history, user_feedback")
    except Exception as e:
        print(f"Migration failed: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_migration())
