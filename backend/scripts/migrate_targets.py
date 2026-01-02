"""
Database migration script for multi-target database support.
Run with: python -m scripts.migrate_targets

This script:
1. Creates the target_databases table
2. Adds target_id FK columns to existing tables
3. Creates a default target from .env TARGET_DATABASE_URL
4. Links existing data to the default target
"""

import asyncio
import os
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from app.services.database import init_db, close_db, get_session
from app.config import get_settings


# SQL statements for creating the target_databases table
CREATE_TARGET_DATABASES_SQL = [
    # Create target_databases table
    """
    CREATE TABLE IF NOT EXISTS target_databases (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        name VARCHAR(100) UNIQUE NOT NULL,
        display_name VARCHAR(200) NOT NULL,
        description TEXT,
        connection_url VARCHAR(500) NOT NULL,
        sync_connection_url VARCHAR(500),
        db_type VARCHAR(50) DEFAULT 'postgresql',
        schema_name VARCHAR(100) DEFAULT 'public',
        is_active BOOLEAN DEFAULT TRUE,
        is_default BOOLEAN DEFAULT FALSE,
        metadata JSONB DEFAULT '{}',
        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
    )
    """,
    # Indexes
    "CREATE INDEX IF NOT EXISTS idx_target_databases_name ON target_databases(name)",
    "CREATE INDEX IF NOT EXISTS idx_target_databases_active ON target_databases(is_active)",
    "CREATE INDEX IF NOT EXISTS idx_target_databases_default ON target_databases(is_default)",
    # Unique partial index for is_default (only one default allowed)
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_target_databases_only_one_default
    ON target_databases (is_default)
    WHERE is_default = true
    """,
]

# SQL statements for adding target_id FK columns
ADD_TARGET_FK_SQL = [
    # Add target_id to schema_descriptions
    """
    ALTER TABLE schema_descriptions
    ADD COLUMN IF NOT EXISTS target_id UUID REFERENCES target_databases(id) ON DELETE CASCADE
    """,
    "CREATE INDEX IF NOT EXISTS idx_schema_descriptions_target ON schema_descriptions(target_id)",

    # Add target_id to fk_relationships
    """
    ALTER TABLE fk_relationships
    ADD COLUMN IF NOT EXISTS target_id UUID REFERENCES target_databases(id) ON DELETE CASCADE
    """,
    "CREATE INDEX IF NOT EXISTS idx_fk_relationships_target ON fk_relationships(target_id)",

    # Add target_id to keyword_mappings
    """
    ALTER TABLE keyword_mappings
    ADD COLUMN IF NOT EXISTS target_id UUID REFERENCES target_databases(id) ON DELETE CASCADE
    """,
    "CREATE INDEX IF NOT EXISTS idx_keyword_mappings_target ON keyword_mappings(target_id)",

    # Add target_id to query_history
    """
    ALTER TABLE query_history
    ADD COLUMN IF NOT EXISTS target_id UUID REFERENCES target_databases(id) ON DELETE SET NULL
    """,
    "CREATE INDEX IF NOT EXISTS idx_query_history_target ON query_history(target_id)",
]


async def get_or_create_default_target(session) -> str:
    """Get or create the default target from .env settings."""
    settings = get_settings()
    target_url = settings.effective_target_db_url

    # Check if default target already exists
    result = await session.execute(
        text("SELECT id FROM target_databases WHERE is_default = true LIMIT 1")
    )
    existing = result.scalar_one_or_none()
    if existing:
        print(f"  Default target already exists: {existing}")
        return str(existing)

    # Extract host info for display name
    try:
        # Parse: postgresql+asyncpg://user:pass@host:port/db
        host_part = target_url.split("@")[-1].split("/")[0]
        db_name = target_url.split("/")[-1].split("?")[0]
        display_name = f"{db_name} ({host_part})"
    except Exception:
        display_name = "Default Target"

    # Create default target
    print(f"  Creating default target: {display_name}")
    result = await session.execute(
        text("""
            INSERT INTO target_databases (name, display_name, connection_url, is_default, is_active)
            VALUES (:name, :display_name, :connection_url, true, true)
            RETURNING id
        """),
        {
            "name": "default",
            "display_name": display_name,
            "connection_url": target_url,
        }
    )
    target_id = result.scalar_one()
    return str(target_id)


async def link_existing_data_to_target(session, target_id: str):
    """Link existing data to the default target."""
    tables = [
        "schema_descriptions",
        "fk_relationships",
        "keyword_mappings",
        "query_history",
    ]

    for table in tables:
        try:
            result = await session.execute(
                text(f"UPDATE {table} SET target_id = :target_id WHERE target_id IS NULL"),
                {"target_id": target_id}
            )
            print(f"  Linked {result.rowcount} rows in {table} to default target")
        except Exception as e:
            print(f"  Warning: Could not update {table}: {e}")


async def run_migration():
    """Run the database migration."""
    print("Initializing database connection...")
    await init_db()

    try:
        print("\n1. Creating target_databases table...")
        async with await get_session() as session:
            for i, sql in enumerate(CREATE_TARGET_DATABASES_SQL, 1):
                print(f"   Executing statement {i}/{len(CREATE_TARGET_DATABASES_SQL)}...")
                try:
                    await session.execute(text(sql))
                except Exception as e:
                    if "already exists" in str(e).lower():
                        print(f"   (already exists, skipping)")
                    else:
                        raise
            await session.commit()
        print("   Done!")

        print("\n2. Adding target_id FK columns...")
        async with await get_session() as session:
            for i, sql in enumerate(ADD_TARGET_FK_SQL, 1):
                print(f"   Executing statement {i}/{len(ADD_TARGET_FK_SQL)}...")
                try:
                    await session.execute(text(sql))
                except Exception as e:
                    if "already exists" in str(e).lower() or "duplicate column" in str(e).lower():
                        print(f"   (already exists, skipping)")
                    else:
                        raise
            await session.commit()
        print("   Done!")

        print("\n3. Creating/getting default target...")
        async with await get_session() as session:
            target_id = await get_or_create_default_target(session)
            await session.commit()
        print("   Done!")

        print("\n4. Linking existing data to default target...")
        async with await get_session() as session:
            await link_existing_data_to_target(session, target_id)
            await session.commit()
        print("   Done!")

        print("\n" + "=" * 50)
        print("Migration completed successfully!")
        print("=" * 50)
        print("\nNext steps:")
        print("1. Restart the backend server")
        print("2. Access /settings/targets to manage target databases")
        print("3. Use the target selector in the header to switch targets")

    except Exception as e:
        print(f"\nMigration failed: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_migration())
