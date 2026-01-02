"""Static Few-shot examples from TEXT_TO_SQL_GUIDE.md.

These examples are used as fallback when no similar golden examples are found,
or as additional context for the LLM to understand domain-specific query patterns.
"""

from typing import Any, Dict, List
import random


# Domain-specific question-SQL examples extracted from TEXT_TO_SQL_GUIDE.md
STATIC_EXAMPLES: Dict[str, List[Dict[str, Any]]] = {
    # 1. 인력/직원 관련
    "resources": [
        {
            "question": "현재 재직 중인 직원 수는?",
            "sql": "SELECT COUNT(*) FROM resources WHERE is_active = true;",
            "category": "인력",
            "keywords": ["재직", "직원", "인원", "수", "카운트"],
        },
        {
            "question": "홍길동의 소속 부서는?",
            "sql": "SELECT o.org_name FROM resources r JOIN organizations o ON r.organization_id = o.id WHERE r.name = '홍길동';",
            "category": "인력",
            "keywords": ["소속", "부서", "조직"],
        },
        {
            "question": "개발1팀 직원 목록",
            "sql": """SELECT r.name, c.code_name as position
FROM resources r
JOIN organizations o ON r.organization_id = o.id
LEFT JOIN codes c ON r.position_id = c.id
WHERE o.org_name = '개발1팀' AND r.is_active = true;""",
            "category": "인력",
            "keywords": ["팀", "직원", "목록", "리스트"],
        },
        {
            "question": "과장 이상 직급 직원",
            "sql": """SELECT r.name, c.code_name
FROM resources r
JOIN codes c ON r.position_id = c.id
WHERE c.sort_order >= 3 AND r.is_active = true;""",
            "category": "인력",
            "keywords": ["직급", "이상", "과장", "부장"],
        },
        {
            "question": "올해 입사한 직원",
            "sql": """SELECT name, join_date
FROM resources
WHERE EXTRACT(YEAR FROM join_date) = EXTRACT(YEAR FROM CURRENT_DATE)
AND is_active = true;""",
            "category": "인력",
            "keywords": ["올해", "입사", "신입"],
        },
    ],
    # 2. 프로젝트 관련
    "projects": [
        {
            "question": "진행 중인 프로젝트 수",
            "sql": "SELECT COUNT(*) FROM projects WHERE status = '진행';",
            "category": "프로젝트",
            "keywords": ["진행", "프로젝트", "수", "카운트"],
        },
        {
            "question": "ABC 고객사 프로젝트",
            "sql": """SELECT p.project_name, p.status
FROM projects p
JOIN customers c ON p.customer_id = c.id
WHERE c.customer_name LIKE '%ABC%';""",
            "category": "프로젝트",
            "keywords": ["고객사", "고객", "프로젝트"],
        },
        {
            "question": "올해 종료 예정 프로젝트",
            "sql": """SELECT project_name, end_date
FROM projects
WHERE status = '진행'
AND EXTRACT(YEAR FROM end_date) = EXTRACT(YEAR FROM CURRENT_DATE);""",
            "category": "프로젝트",
            "keywords": ["올해", "종료", "예정", "완료"],
        },
        {
            "question": "계약금액 1억 이상 프로젝트",
            "sql": "SELECT project_name, contract_amount FROM projects WHERE contract_amount >= 100000000;",
            "category": "프로젝트",
            "keywords": ["계약", "금액", "억", "이상"],
        },
        {
            "question": "홍길동이 참여한 프로젝트",
            "sql": """SELECT p.project_name, pr.allocation_rate
FROM project_resources pr
JOIN projects p ON pr.project_id = p.id
JOIN resources r ON pr.resource_id = r.id
WHERE r.name = '홍길동';""",
            "category": "프로젝트",
            "keywords": ["참여", "투입", "인력"],
        },
    ],
    # 3. 프로젝트 투입 관련
    "project_resources": [
        {
            "question": "프로젝트별 투입 인원 수",
            "sql": """SELECT p.project_name, COUNT(pr.id) as cnt
FROM projects p
LEFT JOIN project_resources pr ON p.id = pr.project_id
WHERE p.status = '진행'
GROUP BY p.id, p.project_name
ORDER BY cnt DESC;""",
            "category": "투입",
            "keywords": ["프로젝트별", "투입", "인원", "수"],
        },
        {
            "question": "현재 투입률 50% 이하인 인력",
            "sql": """SELECT r.name, SUM(pr.allocation_rate) as total_rate
FROM resources r
LEFT JOIN project_resources pr ON r.id = pr.resource_id
WHERE r.is_active = true
AND (pr.end_date IS NULL OR pr.end_date >= CURRENT_DATE)
GROUP BY r.id, r.name
HAVING SUM(pr.allocation_rate) <= 50;""",
            "category": "투입",
            "keywords": ["투입률", "이하", "여유", "가용"],
        },
        {
            "question": "PM 역할로 투입된 인력",
            "sql": """SELECT DISTINCT r.name, p.project_name
FROM project_resources pr
JOIN resources r ON pr.resource_id = r.id
JOIN projects p ON pr.project_id = p.id
JOIN codes c ON pr.role_id = c.id
WHERE c.code_name = 'PM';""",
            "category": "투입",
            "keywords": ["PM", "역할", "투입"],
        },
    ],
    # 4. 출퇴근/근태 관련
    "attendance": [
        {
            "question": "오늘 출근한 직원",
            "sql": """SELECT r.name, a.clock_in
FROM attendance_records a
JOIN resources r ON a.resource_id = r.id
WHERE a.work_date = CURRENT_DATE
AND a.clock_in IS NOT NULL;""",
            "category": "근태",
            "keywords": ["오늘", "출근", "출퇴근"],
        },
        {
            "question": "이번 달 홍길동 근무 시간",
            "sql": """SELECT SUM(work_seconds)/3600.0 as total_hours
FROM attendance_records a
JOIN resources r ON a.resource_id = r.id
WHERE r.name = '홍길동'
AND EXTRACT(YEAR FROM work_date) = EXTRACT(YEAR FROM CURRENT_DATE)
AND EXTRACT(MONTH FROM work_date) = EXTRACT(MONTH FROM CURRENT_DATE);""",
            "category": "근태",
            "keywords": ["이번달", "근무", "시간"],
        },
        {
            "question": "지각 기록 (9시 이후 출근)",
            "sql": """SELECT r.name, a.work_date, a.clock_in
FROM attendance_records a
JOIN resources r ON a.resource_id = r.id
WHERE EXTRACT(HOUR FROM a.clock_in) >= 9
AND EXTRACT(MINUTE FROM a.clock_in) > 0;""",
            "category": "근태",
            "keywords": ["지각", "출근", "9시"],
        },
    ],
    # 5. 휴가 관련
    "leave": [
        {
            "question": "올해 승인된 휴가 현황",
            "sql": """SELECT r.name, SUM(lr.total_days) as used_days
FROM leave_requests lr
JOIN resources r ON lr.resource_id = r.id
WHERE lr.status = '승인'
AND EXTRACT(YEAR FROM lr.start_date) = EXTRACT(YEAR FROM CURRENT_DATE)
GROUP BY r.id, r.name;""",
            "category": "휴가",
            "keywords": ["올해", "휴가", "승인", "사용"],
        },
        {
            "question": "대기 중인 휴가 신청",
            "sql": """SELECT r.name, lr.start_date, lr.end_date, lr.total_days
FROM leave_requests lr
JOIN resources r ON lr.resource_id = r.id
WHERE lr.status IN ('대기', '승인대기');""",
            "category": "휴가",
            "keywords": ["대기", "휴가", "신청"],
        },
        {
            "question": "이번 주 휴가자",
            "sql": """SELECT r.name, lr.start_date, lr.end_date
FROM leave_requests lr
JOIN resources r ON lr.resource_id = r.id
WHERE lr.status = '승인'
AND lr.start_date <= (CURRENT_DATE + INTERVAL '7 days')
AND lr.end_date >= CURRENT_DATE;""",
            "category": "휴가",
            "keywords": ["이번주", "휴가자", "휴가"],
        },
    ],
    # 6. 견적 관련
    "estimates": [
        {
            "question": "이번 달 제출된 견적",
            "sql": """SELECT e.estimate_number, p.project_name, e.total_amount
FROM estimates e
JOIN projects p ON e.project_id = p.id
WHERE EXTRACT(YEAR FROM e.estimate_date) = EXTRACT(YEAR FROM CURRENT_DATE)
AND EXTRACT(MONTH FROM e.estimate_date) = EXTRACT(MONTH FROM CURRENT_DATE);""",
            "category": "견적",
            "keywords": ["이번달", "견적", "제출"],
        },
        {
            "question": "승인 대기 중인 견적",
            "sql": """SELECT e.estimate_number, p.project_name, e.total_amount
FROM estimates e
JOIN projects p ON e.project_id = p.id
WHERE e.status = '제출';""",
            "category": "견적",
            "keywords": ["승인", "대기", "견적"],
        },
        {
            "question": "프로젝트별 견적 합계",
            "sql": """SELECT p.project_name, COUNT(e.id) as cnt, SUM(e.total_amount) as total
FROM projects p
LEFT JOIN estimates e ON p.id = e.project_id
GROUP BY p.id, p.project_name;""",
            "category": "견적",
            "keywords": ["프로젝트별", "견적", "합계"],
        },
    ],
    # 7. 매출 관련
    "revenue": [
        {
            "question": "올해 월별 매출",
            "sql": """SELECT year, month, SUM(revenue_amount) as total
FROM project_monthly_revenues
WHERE year = EXTRACT(YEAR FROM CURRENT_DATE)
GROUP BY year, month
ORDER BY month;""",
            "category": "매출",
            "keywords": ["올해", "월별", "매출"],
        },
        {
            "question": "분기별 매출",
            "sql": """SELECT year, CEIL(month/3.0) as quarter, SUM(revenue_amount) as total
FROM project_monthly_revenues
WHERE year = EXTRACT(YEAR FROM CURRENT_DATE)
GROUP BY year, CEIL(month/3.0)
ORDER BY quarter;""",
            "category": "매출",
            "keywords": ["분기별", "분기", "매출"],
        },
        {
            "question": "고객사별 매출",
            "sql": """SELECT c.customer_name, SUM(pmr.revenue_amount) as total
FROM project_monthly_revenues pmr
JOIN projects p ON pmr.project_id = p.id
JOIN customers c ON p.customer_id = c.id
WHERE pmr.year = EXTRACT(YEAR FROM CURRENT_DATE)
GROUP BY c.id, c.customer_name
ORDER BY total DESC;""",
            "category": "매출",
            "keywords": ["고객사별", "고객", "매출"],
        },
    ],
}


def get_all_static_examples() -> List[Dict[str, Any]]:
    """Get all static examples as a flat list."""
    all_examples = []
    for category_examples in STATIC_EXAMPLES.values():
        all_examples.extend(category_examples)
    return all_examples


def get_examples_by_category(category: str) -> List[Dict[str, Any]]:
    """Get static examples by category key.

    Args:
        category: One of 'resources', 'projects', 'project_resources',
                  'attendance', 'leave', 'estimates', 'revenue'

    Returns:
        List of examples for that category
    """
    return STATIC_EXAMPLES.get(category, [])


def find_relevant_examples(
    user_query: str,
    max_examples: int = 3,
) -> List[Dict[str, Any]]:
    """Find relevant static examples based on keyword matching.

    This is a simple keyword-based matching for quick lookups.
    For semantic similarity, use the golden examples with embeddings.

    Args:
        user_query: User's natural language question
        max_examples: Maximum number of examples to return

    Returns:
        List of relevant examples with similarity scores
    """
    query_lower = user_query.lower()
    scored_examples = []

    for example in get_all_static_examples():
        score = 0
        keywords = example.get("keywords", [])

        for keyword in keywords:
            if keyword.lower() in query_lower:
                score += 1

        if score > 0:
            scored_examples.append({
                **example,
                "keyword_score": score,
                "source": "static_guide",
            })

    # Sort by score descending
    scored_examples.sort(key=lambda x: x["keyword_score"], reverse=True)

    return scored_examples[:max_examples]


def get_random_examples(count: int = 2) -> List[Dict[str, Any]]:
    """Get random static examples for variety.

    Useful when no similar examples are found - provides
    some context about the database structure.

    Args:
        count: Number of random examples to return

    Returns:
        List of random examples
    """
    all_examples = get_all_static_examples()
    if len(all_examples) <= count:
        return [
            {**ex, "source": "static_guide"}
            for ex in all_examples
        ]

    selected = random.sample(all_examples, count)
    return [
        {**ex, "source": "static_guide"}
        for ex in selected
    ]


def format_static_examples_for_prompt(examples: List[Dict[str, Any]]) -> str:
    """Format static examples for inclusion in LLM prompt.

    Args:
        examples: List of static example dictionaries

    Returns:
        Formatted string for the prompt
    """
    if not examples:
        return ""

    lines = ["\n### Reference Examples from Guide:"]

    for ex in examples:
        lines.append(f"Question: {ex['question']}")
        lines.append(f"SQL: {ex['sql']}")
        lines.append("")

    return "\n".join(lines)
