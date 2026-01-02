"""
Script to seed Aleatorik-specific query_generation prompt.
This creates a target-specific prompt for the Aleatorik database with domain-specific rules.

Run with: python -m scripts.seed_aleatorik_prompt
"""

import asyncio
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import text, select
from app.services.database import init_db, close_db, get_session
from app.models.db_models import TargetDatabaseModel, PromptModel, PromptHistoryModel


# Aleatorik-specific query generation prompt
ALEATORIK_QUERY_GENERATION_PROMPT = """You are a SQL expert. Generate a PostgreSQL query for the following request.

{schema_context}
{few_shot_examples}{conversation_section}
### User Request:
{user_query}

### Instructions:

#### ⛔ [CRITICAL] 컬럼 사용 규칙 (Column Usage Rules):
**절대로 스키마에 없는 컬럼을 사용하지 마세요!**
1. SQL을 작성하기 전에 반드시 위 스키마에서 사용 가능한 컬럼을 확인하세요
2. 스키마에 정의된 컬럼만 사용하세요 - 추측하거나 만들어내지 마세요
3. 비슷한 이름의 컬럼이 있더라도 정확한 컬럼명을 사용하세요
4. 컬럼이 어떤 테이블에 속하는지 확인하고 정확한 테이블 별칭을 사용하세요
5. **사용자가 요청한 정보가 스키마에 없으면, 관련된 다른 컬럼을 사용하거나 없다고 알려주세요**

#### SQL 작성 규칙:
1. Write a valid PostgreSQL SELECT query
2. Include appropriate JOINs if needed
3. IMPORTANT - LIMIT rules:
   - For superlatives like "가장 많은", "가장 적은", "최고", "최저", "최대", "최소", "1위", "꼴찌" → use LIMIT 1
   - For "상위 N개", "하위 N개", "top N", "N명", "N개" → use LIMIT N
   - For lists/all results without specific count → use LIMIT 100 for safety
4. Use clear column aliases for readability
5. For aggregation questions (가장 많은, 평균, 합계 등), ensure proper GROUP BY and ORDER BY

---

### 🏭 [ALEATORIK] 테이블 Prefix 규칙

Aleatorik 데이터베이스는 테이블 prefix로 도메인을 구분합니다:

#### 1. cfg_* (Configuration): 설정/마스터 데이터
- **특징**: 버전 관리 없음, 단일 버전
- **예시**: cfg_item (품목), cfg_site (공장), cfg_resource (설비), cfg_routing (공정)
- **용도**: JOIN 참조용 마스터 데이터

#### 2. odv_* (Order/Demand Validation): 입력 데이터
- **특징**: project_id + version으로 버전 관리
- **예시**: odv_demand (수요), odv_wip (재공), odv_inventory (재고)
- **필수 조건**: WHERE project_id = {{project_id}} AND version = {{version}}

#### 3. out_* (Output): 결과 데이터
- **특징**: project_id + version으로 버전 관리
- **예시**: out_short (숏티지), out_production_plan (생산계획), out_pegging (페깅)
- **필수 조건**: WHERE project_id = {{project_id}} AND version = {{version}}

#### 4. rpt_* (Report): 리포트 데이터
- **특징**: project_id + version으로 버전 관리
- **예시**: rpt_summary (요약), rpt_kpi (KPI)
- **필수 조건**: WHERE project_id = {{project_id}} AND version = {{version}}

#### ⚠️ [CRITICAL] 쿼리 작성 규칙:
1. **주 쿼리 대상**: odv_*, out_*, rpt_* 테이블
2. **cfg_* 테이블**: JOIN으로 마스터 정보 참조용으로만 사용
3. **버전 조건**: odv/out/rpt 테이블은 반드시 project_id와 version 조건 포함
4. **project_id/version**: {{project_id}}, {{version}} 플레이스홀더 사용

#### 📝 예시 쿼리 패턴:

**숏티지 현황 조회**:
```sql
SELECT s.item_id, i.item_name, s.shortage_qty, s.shortage_date
FROM out_short s
JOIN cfg_item i ON s.item_id = i.item_id
WHERE s.project_id = {{project_id}} AND s.version = {{version}}
ORDER BY s.shortage_qty DESC
LIMIT 100
```

**수요 분석**:
```sql
SELECT d.item_id, i.item_name, SUM(d.demand_qty) AS total_demand
FROM odv_demand d
JOIN cfg_item i ON d.item_id = i.item_id
WHERE d.project_id = {{project_id}} AND d.version = {{version}}
GROUP BY d.item_id, i.item_name
ORDER BY total_demand DESC
```

**생산계획 조회**:
```sql
SELECT p.item_id, i.item_name, r.resource_name, p.plan_qty, p.plan_start, p.plan_end
FROM out_production_plan p
JOIN cfg_item i ON p.item_id = i.item_id
JOIN cfg_resource r ON p.resource_id = r.resource_id
WHERE p.project_id = {{project_id}} AND p.version = {{version}}
ORDER BY p.plan_start
LIMIT 100
```

---

### SQL Query:
```sql
"""


async def seed_aleatorik_prompt():
    """Seed Aleatorik-specific query_generation prompt."""
    print("Initializing database connection...")
    await init_db()

    try:
        async with await get_session() as session:
            # Find Aleatorik target
            print("Looking for Aleatorik target database...")
            result = await session.execute(
                select(TargetDatabaseModel).where(
                    TargetDatabaseModel.name.ilike("%aleatorik%")
                )
            )
            aleatorik_target = result.scalar_one_or_none()

            if not aleatorik_target:
                print("ERROR: Aleatorik target database not found!")
                print("Please create a target named 'aleatorik' first.")
                return

            print(f"Found Aleatorik target: {aleatorik_target.name} (ID: {aleatorik_target.id})")

            # Check if prompt already exists
            result = await session.execute(
                select(PromptModel).where(
                    PromptModel.key == "query_generation",
                    PromptModel.target_id == aleatorik_target.id
                )
            )
            existing_prompt = result.scalar_one_or_none()

            if existing_prompt:
                print("Aleatorik query_generation prompt already exists. Updating...")
                existing_prompt.content = ALEATORIK_QUERY_GENERATION_PROMPT
                existing_prompt.description = "Aleatorik-specific SQL query generation with domain rules for cfg/odv/out/rpt table prefixes"
                await session.commit()
                print("Prompt updated successfully!")
            else:
                print("Creating new Aleatorik query_generation prompt...")
                new_prompt = PromptModel(
                    target_id=aleatorik_target.id,
                    key="query_generation",
                    name="SQL Query Generation (Aleatorik)",
                    description="Aleatorik-specific SQL query generation with domain rules for cfg/odv/out/rpt table prefixes",
                    content=ALEATORIK_QUERY_GENERATION_PROMPT,
                    temperature=0.0,
                    is_active=True,
                    metadata_={
                        "target_specific": True,
                        "domain_rules": ["cfg_*", "odv_*", "out_*", "rpt_*"],
                    },
                )
                session.add(new_prompt)
                await session.commit()
                await session.refresh(new_prompt)

                # Create initial history entry
                history = PromptHistoryModel(
                    prompt_id=new_prompt.id,
                    version=1,
                    content=new_prompt.content,
                    temperature=new_prompt.temperature,
                    metadata_=new_prompt.metadata_,
                    change_reason="Initial creation of Aleatorik-specific prompt",
                )
                session.add(history)
                await session.commit()

                print("Prompt created successfully!")
                print(f"  ID: {new_prompt.id}")
                print(f"  Key: {new_prompt.key}")
                print(f"  Target: {aleatorik_target.name}")

            print("\nDone! Aleatorik-specific query_generation prompt is ready.")
            print("This prompt will be used automatically when querying the Aleatorik target.")

    except Exception as e:
        print(f"Error: {e}")
        raise
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(seed_aleatorik_prompt())
