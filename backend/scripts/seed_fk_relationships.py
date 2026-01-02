"""
Seed script for FK relationships table.
Migrates existing hardcoded FK mappings from er_diagram_parser to database.

Run with: python -m scripts.seed_fk_relationships
"""

import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text
from app.services.database import init_db, close_db, get_session
from app.services.fk_relationship_service import FKRelationshipService, CODES_CATEGORY_MAP

# Existing FK mappings from er_diagram_parser.py
EXISTING_FK_MAPPINGS = {
    # === projects table ===
    "projects": [
        ("customer_id", "customers", "customer_name"),
        ("winning_rate_id", "codes", "code_name"),
        ("revenue_dept_id", "organizations", "org_name"),
        ("revenue_type_id", "codes", "code_name"),
        ("sales_resource_id", "resources", "name"),
        ("sales_resource2_id", "resources", "name"),
        ("parent_project_id", "projects", "project_name"),
    ],
    # === resources table ===
    "resources": [
        ("organization_id", "organizations", "org_name"),
        ("position_id", "codes", "code_name"),
        ("user_id", "users", "name"),
        ("approver_id", "resources", "name"),
    ],
    # === organizations table ===
    "organizations": [
        ("parent_org_id", "organizations", "org_name"),
        ("manager_resource_id", "resources", "name"),
    ],
    # === customers table ===
    "customers": [
        ("industry_id", "codes", "code_name"),
    ],
    # === project_resources table ===
    "project_resources": [
        ("project_id", "projects", "project_name"),
        ("resource_id", "resources", "name"),
        ("role_id", "codes", "code_name"),
    ],
    # === project_monthly_revenues table ===
    "project_monthly_revenues": [
        ("project_id", "projects", "project_name"),
    ],
    # === estimates table ===
    "estimates": [
        ("project_id", "projects", "project_name"),
        ("created_by", "users", "name"),
        ("sales_resource_id", "resources", "name"),
    ],
    # === estimate_labors table ===
    "estimate_labors": [
        ("estimate_id", "estimates", "estimate_number"),
        ("role_id", "codes", "code_name"),
        ("grade_id", "codes", "code_name"),
    ],
    # === estimate_labor_months table ===
    "estimate_labor_months": [
        ("estimate_labor_id", "estimate_labors", "id"),
    ],
    # === labor_rates table ===
    "labor_rates": [
        ("grade_id", "codes", "code_name"),
    ],
    # === labor_costs table ===
    "labor_costs": [
        ("grade_id", "codes", "code_name"),
    ],
    # === leave_requests table ===
    "leave_requests": [
        ("resource_id", "resources", "name"),
        ("leave_type_id", "codes", "code_name"),
        ("approver_id", "users", "name"),
    ],
    # === support_requests table ===
    "support_requests": [
        ("requester_id", "resources", "name"),
        ("processor_id", "resources", "name"),
        ("type_id", "support_request_types", "type_name"),
    ],
    # === approval_requests table ===
    "approval_requests": [
        ("requester_id", "users", "name"),
        ("template_id", "approval_templates", "name"),
    ],
    # === codes table ===
    "codes": [
        ("category_id", "categories", "category_name"),
        ("parent_code_id", "codes", "code_name"),
    ],
    # === categories table ===
    "categories": [
        ("parent_category_id", "categories", "category_name"),
    ],
}


async def seed_existing_mappings():
    """Seed database with existing FK mappings."""
    print("Initializing database connection...")
    await init_db()

    created = 0
    skipped = 0

    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)

            for table_name, fks in EXISTING_FK_MAPPINGS.items():
                for column, ref_table, display_col in fks:
                    # Check if already exists
                    existing = await service.get_relationship(table_name, column)
                    if existing:
                        print(f"  Skipping existing: {table_name}.{column}")
                        skipped += 1
                        continue

                    # Build metadata
                    metadata = {}
                    if ref_table == "codes" and column in CODES_CATEGORY_MAP:
                        metadata["category"] = CODES_CATEGORY_MAP[column]

                    # Create relationship
                    await service.create_relationship(
                        source_table=table_name,
                        source_column=column,
                        target_table=ref_table,
                        target_column="id",
                        display_column=display_col,
                        inference_method="manual",  # These are manually verified from ER diagram
                        confidence=1.0,
                        is_verified=True,  # Mark as verified since they're from documentation
                        metadata=metadata,
                    )
                    print(f"  Created: {table_name}.{column} → {ref_table}")
                    created += 1

            await session.commit()

        print(f"\nSeed completed: {created} created, {skipped} skipped")

    except Exception as e:
        print(f"Seed failed: {e}")
        raise
    finally:
        await close_db()


async def run_inference():
    """Run FK inference to find additional relationships."""
    print("\nRunning FK inference...")
    await init_db()

    try:
        async with await get_session() as session:
            service = FKRelationshipService(session)
            result = await service.sync_inferred_relationships(overwrite=False)
            print(f"Inference result: {result}")

    except Exception as e:
        print(f"Inference failed: {e}")
        raise
    finally:
        await close_db()


async def main():
    """Run full seeding process."""
    print("=" * 50)
    print("FK Relationships Seed Script")
    print("=" * 50)

    # Step 1: Seed existing mappings
    print("\nStep 1: Seeding existing FK mappings from er_diagram_parser...")
    await seed_existing_mappings()

    # Step 2: Run inference for additional relationships
    print("\nStep 2: Running FK inference for additional relationships...")
    await run_inference()

    print("\n" + "=" * 50)
    print("Seeding completed!")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
