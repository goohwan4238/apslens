"""
Sync default prompts to database.
Updates existing prompts with content from default_prompts.py.
Run with: python -m scripts.sync_prompts
"""

import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select
from app.services.database import init_db, close_db, get_session
from app.services.default_prompts import get_all_default_prompts
from app.models.db_models import PromptModel, PromptHistoryModel
from sqlalchemy import func


async def sync_prompts():
    """Sync default prompts to database."""
    print("Initializing database connection...")
    await init_db()

    try:
        default_prompts = get_all_default_prompts()
        print(f"Found {len(default_prompts)} default prompts to sync")

        async with await get_session() as session:
            for key, data in default_prompts.items():
                print(f"\nProcessing prompt: {key}")

                # Check if prompt exists
                result = await session.execute(
                    select(PromptModel).where(PromptModel.key == key)
                )
                prompt = result.scalar_one_or_none()

                if prompt:
                    # Compare content
                    if prompt.content != data["content"]:
                        print(f"  Updating content...")

                        # Get current version
                        version_result = await session.execute(
                            select(func.max(PromptHistoryModel.version))
                            .where(PromptHistoryModel.prompt_id == prompt.id)
                        )
                        current_version = version_result.scalar() or 0
                        new_version = current_version + 1

                        # Create history entry
                        history = PromptHistoryModel(
                            prompt_id=prompt.id,
                            version=new_version,
                            content=data["content"],
                            temperature=data.get("temperature", prompt.temperature),
                            metadata_=data.get("metadata", {}),
                            change_reason="Sync from default_prompts.py",
                            changed_by="sync_script",
                        )
                        session.add(history)

                        # Update prompt
                        prompt.content = data["content"]
                        prompt.name = data.get("name", prompt.name)
                        prompt.description = data.get("description", prompt.description)
                        prompt.temperature = data.get("temperature", prompt.temperature)

                        print(f"  Updated to version {new_version}")
                    else:
                        print(f"  Content unchanged, skipping")
                else:
                    # Insert new prompt
                    print(f"  Creating new prompt...")
                    new_prompt = PromptModel(
                        key=key,
                        name=data["name"],
                        description=data.get("description"),
                        content=data["content"],
                        temperature=data.get("temperature", 0.0),
                        is_active=True,
                        metadata_=data.get("metadata", {}),
                    )
                    session.add(new_prompt)
                    await session.flush()

                    # Create initial history
                    history = PromptHistoryModel(
                        prompt_id=new_prompt.id,
                        version=1,
                        content=new_prompt.content,
                        temperature=new_prompt.temperature,
                        metadata_=new_prompt.metadata_,
                        change_reason="Initial creation from sync",
                        changed_by="sync_script",
                    )
                    session.add(history)
                    print(f"  Created")

            await session.commit()

        print("\nSync completed successfully!")
    except Exception as e:
        print(f"Sync failed: {e}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(sync_prompts())
