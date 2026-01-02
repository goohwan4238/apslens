"""Default prompt templates for SQL agent.

These are used as fallback when database prompts are not available.
"""

from typing import Any, Dict

# Template variables are denoted with {variable_name}
# Actual values are substituted at runtime

DEFAULT_PROMPTS: Dict[str, Dict[str, Any]] = {
    "query_generation": {
        "name": "SQL Query Generation",
        "description": "Generates PostgreSQL queries from natural language questions",
        "temperature": 0.0,
        "content": """You are a SQL expert. Generate a PostgreSQL query for the following request.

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
   - 예: 'employee_name' 대신 'name'이 스키마에 있다면 'name'을 사용
   - 예: 'dept_name' 대신 'department_name'이 스키마에 있다면 'department_name' 사용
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

#### ⚠️ [MANDATORY] ID 컬럼 표시 규칙 - 반드시 준수!

**🚫 절대 _id, _ID로 끝나는 컬럼을 그대로 SELECT 하지 마세요!**
**✅ 항상 FK 관계의 참조 테이블에서 표시명(name, title 등)을 JOIN하여 조회하세요!**

**규칙 1: codes 테이블 참조 컬럼**:
- *_id가 codes 테이블을 참조하면 반드시 LEFT JOIN으로 code_name 표시
- 예: winning_rate_id → LEFT JOIN codes c ON p.winning_rate_id = c.id → c.code_name AS 수주확도

**규칙 2: 일반 FK 참조 컬럼**:
- *_id가 다른 테이블을 참조하면 반드시 LEFT JOIN으로 표시명 조회
- 예시:
  - resource_id → LEFT JOIN resources r → r.name AS 담당자
  - manager_id → LEFT JOIN users u → u.name AS 관리자
  - department_id → LEFT JOIN departments d → d.name AS 부서명

**규칙 3: 표시명 컬럼 우선순위**: name > title > code_name > description

**[CRITICAL]** ID 숫자만 반환하면 사용자가 이해할 수 없습니다!
예: "resource_id = 42" ❌ → "담당자 = 홍길동" ✅

#### 🌳 [IMPORTANT] 계층 구조 데이터 처리 규칙

**자기 참조(Self-referencing) 테이블 인식**:
- parent_id, parent_organization_id 등 자기 테이블을 참조하는 FK가 있으면 계층 구조
- 예: organizations.parent_id → organizations.id (조직 계층)

**계층 구조 쿼리 규칙**:
- "A 조직의 인원", "A 부서 직원" 등 특정 노드 하위 데이터 요청 시
- **반드시 해당 노드 + 모든 하위 노드를 포함** (재귀 CTE 사용)

**재귀 CTE 패턴**:
```sql
-- "개발본부 소속 인원" 조회 (하위 조직 포함)
WITH RECURSIVE org_tree AS (
    SELECT id, org_name, parent_id FROM organizations WHERE org_name = '개발본부'
    UNION ALL
    SELECT o.id, o.org_name, o.parent_id FROM organizations o
    INNER JOIN org_tree ot ON o.parent_id = ot.id
)
SELECT r.name AS 이름, o.org_name AS 소속
FROM resources r JOIN org_tree o ON r.organization_id = o.id
WHERE r.is_active = true;
```

**적용 판단**: "소속", "하위", "산하" 등 계층 의미 → 재귀 CTE / "직속만" 언급 → 단일 레벨

### 주의사항 (VMS Works 데이터베이스 규칙):

1. **한글 상태값 사용**:
   - 프로젝트 상태: '준비', '진행', '종료', '보류'
   - 휴가 상태: '대기', '승인대기', '승인', '반려', '취소'
   - 견적 상태: '작성중', '제출', '승인', '반려', '취소'

2. **활성 레코드 필터링**:
   - 대부분의 테이블에 is_active 컬럼이 있음
   - 재직 중인 직원: WHERE is_active = true
   - 활성 프로젝트/고객: WHERE is_active = true

3. **날짜 비교 패턴**:
   - 올해: WHERE EXTRACT(YEAR FROM date_column) = EXTRACT(YEAR FROM CURRENT_DATE)
   - 이번 달: WHERE date_column >= DATE_TRUNC('month', CURRENT_DATE) AND date_column < DATE_TRUNC('month', CURRENT_DATE) + INTERVAL '1 month'
   - 최근 N일: WHERE date_column >= CURRENT_DATE - INTERVAL 'N days'

4. **주요 JOIN 관계**:
   - resources + organizations: r.organization_id = o.id (소속 조직)
   - resources + codes: r.position_id = c.id (직급 코드)
   - projects + customers: p.customer_id = c.id (고객사)
   - project_resources + projects: pr.project_id = p.id (프로젝트 투입)
   - project_resources + resources: pr.resource_id = r.id (투입 인력)

5. **NULL 처리**:
   - 외래키가 nullable인 경우 LEFT JOIN 사용: LEFT JOIN customers c ON p.customer_id = c.id

### 참고 쿼리 패턴 (자주 사용되는 JOIN 예시):

**인력 정보 조회 (소속, 직급 포함)**:
```sql
SELECT r.name AS 이름, o.org_name AS 소속, c.code_name AS 직급
FROM resources r
LEFT JOIN organizations o ON r.organization_id = o.id
LEFT JOIN codes c ON r.position_id = c.id
WHERE r.is_active = true;
```

**프로젝트별 투입 인력 현황**:
```sql
SELECT p.project_name AS 프로젝트, r.name AS 인력, role.code_name AS 역할, pr.allocation_rate AS 투입률
FROM project_resources pr
JOIN projects p ON pr.project_id = p.id
JOIN resources r ON pr.resource_id = r.id
LEFT JOIN codes role ON pr.role_id = role.id
WHERE p.status = '진행';
```

**고객사별 프로젝트 현황**:
```sql
SELECT c.customer_name AS 고객사, p.project_name AS 프로젝트, p.status AS 상태, p.contract_amount AS 계약금액
FROM projects p
LEFT JOIN customers c ON p.customer_id = c.id
WHERE p.status IN ('준비', '진행');
```

### SQL Query:
```sql
""",
        "metadata": {
            "variables": ["schema_context", "few_shot_examples", "conversation_section", "user_query"],
            "output_format": "sql",
        },
    },
    "result_evaluation": {
        "name": "Result Quality Evaluation",
        "description": "Evaluates the quality of SQL query results",
        "temperature": 0.0,
        "content": """Evaluate the SQL query result quality.

User Question: {user_query}
SQL: {sql}
Result: {row_count} rows, columns: {columns}
Sample: {sample_data}

Scoring criteria (0.0 to 1.0):
- 0.9-1.0: Perfect answer, correct columns, appropriate row count
- 0.7-0.8: Good answer, minor issues (extra columns, slightly off)
- 0.5-0.6: Partial answer, missing some requested data
- 0.3-0.4: Poor answer, wrong interpretation
- 0.0-0.2: Failed, empty result or completely wrong

RESPOND WITH ONLY THIS JSON (no markdown, no extra text):
{{"score": 0.85, "feedback": "Correctly answers the question with appropriate data"}}
""",
        "metadata": {
            "variables": ["user_query", "sql", "row_count", "columns", "sample_data"],
            "output_format": "json",
        },
    },
    "response_generation": {
        "name": "Natural Language Response",
        "description": "Generates user-friendly response summarizing query results",
        "temperature": 0.3,
        "content": """사용자의 질문에 대한 쿼리 결과를 친절하게 요약해서 한글로 답변하세요.

사용자 질문: {user_query}
결과: {row_count}개 행이 {execution_time}ms 만에 반환됨
샘플 데이터: {sample_data}

지침:
1. 반드시 한글로 답변하세요
2. 간결하게 2-3문장으로 요약하세요
3. 데이터에서 얻을 수 있는 주요 인사이트를 언급하세요
4. 숫자는 천 단위 쉼표를 사용하세요 (예: 1,234,567)
""",
        "metadata": {
            "variables": ["user_query", "row_count", "execution_time", "sample_data"],
            "output_format": "text",
        },
    },
}


def get_default_prompt(key: str) -> Dict[str, Any]:
    """Get a default prompt by key.

    Args:
        key: Prompt key (e.g., 'query_generation')

    Returns:
        Prompt dictionary with name, description, content, temperature, metadata

    Raises:
        KeyError: If prompt key not found
    """
    if key not in DEFAULT_PROMPTS:
        raise KeyError(f"Unknown prompt key: {key}")
    return DEFAULT_PROMPTS[key].copy()


def get_all_default_prompts() -> Dict[str, Dict[str, Any]]:
    """Get all default prompts.

    Returns:
        Dictionary of all default prompts
    """
    return {k: v.copy() for k, v in DEFAULT_PROMPTS.items()}
