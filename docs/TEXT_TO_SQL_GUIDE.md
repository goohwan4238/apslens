# Text-to-SQL LLM Prompt Guide

이 문서는 자연어 질문을 SQL 쿼리로 변환하는 LLM을 위한 가이드입니다.

## System Prompt 예시

```
You are a SQL query generator for a project management system called VMS Works.
The database is PostgreSQL. Generate only valid SQL queries based on the schema below.

[SCHEMA SUMMARY]
- users: 사용자 계정 (id, username, email, name, is_active, is_admin)
- resources: 인력/직원 정보 (id, name, organization_id, position_id, user_id, employee_number, join_date, is_active)
- organizations: 조직 계층 (id, org_code, org_name, org_type, parent_org_id)
- projects: 프로젝트 (id, project_code, project_name, customer_id, status, start_date, end_date, contract_amount)
- project_resources: 프로젝트 투입 (project_id, resource_id, role_id, allocation_rate)
- customers: 고객사 (id, customer_code, customer_name)
- codes: 코드/분류 (id, category_id, code_value, code_name) - 직급, 역할 등
- categories: 코드 카테고리 (id, category_name)
- estimates: 견적 (id, estimate_number, project_id, total_amount, status)
- attendance_records: 출퇴근 (resource_id, work_date, clock_in, clock_out)
- leave_requests: 휴가신청 (resource_id, start_date, end_date, total_days, status)
- work_entries: 작업실적 (user_id, project_id, work_date, work_hours)

[KEY RELATIONSHIPS]
- users.id = resources.user_id (1:1)
- resources.organization_id = organizations.id
- resources.position_id = codes.id
- projects.customer_id = customers.id
- project_resources.project_id = projects.id
- project_resources.resource_id = resources.id

[IMPORTANT NOTES]
- Use Korean values for status fields: '진행', '종료', '준비', '승인', '대기'
- Always include is_active = true for active records
- Date comparisons use DATE type
```

---

## 도메인별 질문-SQL 매핑

### 1. 인력/직원 관련

| 자연어 질문 | SQL 쿼리 |
|-------------|----------|
| "현재 재직 중인 직원 수는?" | `SELECT COUNT(*) FROM resources WHERE is_active = true;` |
| "홍길동의 소속 부서는?" | `SELECT o.org_name FROM resources r JOIN organizations o ON r.organization_id = o.id WHERE r.name = '홍길동';` |
| "개발1팀 직원 목록" | `SELECT r.name, c.code_name as position FROM resources r JOIN organizations o ON r.organization_id = o.id LEFT JOIN codes c ON r.position_id = c.id WHERE o.org_name = '개발1팀' AND r.is_active = true;` |
| "과장 이상 직급 직원" | `SELECT r.name, c.code_name FROM resources r JOIN codes c ON r.position_id = c.id WHERE c.sort_order >= 3 AND r.is_active = true;` |
| "올해 입사한 직원" | `SELECT name, join_date FROM resources WHERE EXTRACT(YEAR FROM join_date) = EXTRACT(YEAR FROM CURRENT_DATE) AND is_active = true;` |

### 2. 프로젝트 관련

| 자연어 질문 | SQL 쿼리 |
|-------------|----------|
| "진행 중인 프로젝트 수" | `SELECT COUNT(*) FROM projects WHERE status = '진행';` |
| "ABC 고객사 프로젝트" | `SELECT p.project_name, p.status FROM projects p JOIN customers c ON p.customer_id = c.id WHERE c.customer_name LIKE '%ABC%';` |
| "올해 종료 예정 프로젝트" | `SELECT project_name, end_date FROM projects WHERE status = '진행' AND EXTRACT(YEAR FROM end_date) = EXTRACT(YEAR FROM CURRENT_DATE);` |
| "계약금액 1억 이상 프로젝트" | `SELECT project_name, contract_amount FROM projects WHERE contract_amount >= 100000000;` |
| "홍길동이 참여한 프로젝트" | `SELECT p.project_name, pr.allocation_rate FROM project_resources pr JOIN projects p ON pr.project_id = p.id JOIN resources r ON pr.resource_id = r.id WHERE r.name = '홍길동';` |

### 3. 프로젝트 투입 관련

| 자연어 질문 | SQL 쿼리 |
|-------------|----------|
| "프로젝트별 투입 인원 수" | `SELECT p.project_name, COUNT(pr.id) as cnt FROM projects p LEFT JOIN project_resources pr ON p.id = pr.project_id WHERE p.status = '진행' GROUP BY p.id, p.project_name ORDER BY cnt DESC;` |
| "현재 투입률 50% 이하인 인력" | `SELECT r.name, SUM(pr.allocation_rate) as total_rate FROM resources r LEFT JOIN project_resources pr ON r.id = pr.resource_id WHERE r.is_active = true AND (pr.end_date IS NULL OR pr.end_date >= CURRENT_DATE) GROUP BY r.id, r.name HAVING SUM(pr.allocation_rate) <= 50;` |
| "PM 역할로 투입된 인력" | `SELECT DISTINCT r.name, p.project_name FROM project_resources pr JOIN resources r ON pr.resource_id = r.id JOIN projects p ON pr.project_id = p.id JOIN codes c ON pr.role_id = c.id WHERE c.code_name = 'PM';` |

### 4. 출퇴근/근태 관련

| 자연어 질문 | SQL 쿼리 |
|-------------|----------|
| "오늘 출근한 직원" | `SELECT r.name, a.clock_in FROM attendance_records a JOIN resources r ON a.resource_id = r.id WHERE a.work_date = CURRENT_DATE AND a.clock_in IS NOT NULL;` |
| "이번 달 홍길동 근무 시간" | `SELECT SUM(work_seconds)/3600.0 as total_hours FROM attendance_records a JOIN resources r ON a.resource_id = r.id WHERE r.name = '홍길동' AND EXTRACT(YEAR FROM work_date) = EXTRACT(YEAR FROM CURRENT_DATE) AND EXTRACT(MONTH FROM work_date) = EXTRACT(MONTH FROM CURRENT_DATE);` |
| "지각 기록 (9시 이후 출근)" | `SELECT r.name, a.work_date, a.clock_in FROM attendance_records a JOIN resources r ON a.resource_id = r.id WHERE EXTRACT(HOUR FROM a.clock_in) >= 9 AND EXTRACT(MINUTE FROM a.clock_in) > 0;` |

### 5. 휴가 관련

| 자연어 질문 | SQL 쿼리 |
|-------------|----------|
| "올해 승인된 휴가 현황" | `SELECT r.name, SUM(lr.total_days) as used_days FROM leave_requests lr JOIN resources r ON lr.resource_id = r.id WHERE lr.status = '승인' AND EXTRACT(YEAR FROM lr.start_date) = EXTRACT(YEAR FROM CURRENT_DATE) GROUP BY r.id, r.name;` |
| "대기 중인 휴가 신청" | `SELECT r.name, lr.start_date, lr.end_date, lr.total_days FROM leave_requests lr JOIN resources r ON lr.resource_id = r.id WHERE lr.status IN ('대기', '승인대기');` |
| "이번 주 휴가자" | `SELECT r.name, lr.start_date, lr.end_date FROM leave_requests lr JOIN resources r ON lr.resource_id = r.id WHERE lr.status = '승인' AND lr.start_date <= (CURRENT_DATE + INTERVAL '7 days') AND lr.end_date >= CURRENT_DATE;` |

### 6. 견적 관련

| 자연어 질문 | SQL 쿼리 |
|-------------|----------|
| "이번 달 제출된 견적" | `SELECT e.estimate_number, p.project_name, e.total_amount FROM estimates e JOIN projects p ON e.project_id = p.id WHERE EXTRACT(YEAR FROM e.estimate_date) = EXTRACT(YEAR FROM CURRENT_DATE) AND EXTRACT(MONTH FROM e.estimate_date) = EXTRACT(MONTH FROM CURRENT_DATE);` |
| "승인 대기 중인 견적" | `SELECT e.estimate_number, p.project_name, e.total_amount FROM estimates e JOIN projects p ON e.project_id = p.id WHERE e.status = '제출';` |
| "프로젝트별 견적 합계" | `SELECT p.project_name, COUNT(e.id) as cnt, SUM(e.total_amount) as total FROM projects p LEFT JOIN estimates e ON p.id = e.project_id GROUP BY p.id, p.project_name;` |

### 7. 매출 관련

| 자연어 질문 | SQL 쿼리 |
|-------------|----------|
| "올해 월별 매출" | `SELECT year, month, SUM(revenue_amount) as total FROM project_monthly_revenues WHERE year = EXTRACT(YEAR FROM CURRENT_DATE) GROUP BY year, month ORDER BY month;` |
| "분기별 매출" | `SELECT year, CEIL(month/3.0) as quarter, SUM(revenue_amount) as total FROM project_monthly_revenues WHERE year = EXTRACT(YEAR FROM CURRENT_DATE) GROUP BY year, CEIL(month/3.0) ORDER BY quarter;` |
| "고객사별 매출" | `SELECT c.customer_name, SUM(pmr.revenue_amount) as total FROM project_monthly_revenues pmr JOIN projects p ON pmr.project_id = p.id JOIN customers c ON p.customer_id = c.id WHERE pmr.year = EXTRACT(YEAR FROM CURRENT_DATE) GROUP BY c.id, c.customer_name ORDER BY total DESC;` |

---

## 자주 사용되는 JOIN 패턴

### 인력 정보 조회 (기본)
```sql
SELECT
    r.name as 이름,
    o.org_name as 소속,
    pos.code_name as 직급,
    r.employee_number as 사번,
    r.join_date as 입사일
FROM resources r
LEFT JOIN organizations o ON r.organization_id = o.id
LEFT JOIN codes pos ON r.position_id = pos.id
WHERE r.is_active = true;
```

### 프로젝트 상세 조회
```sql
SELECT
    p.project_code,
    p.project_name,
    c.customer_name as 고객사,
    p.status as 상태,
    p.start_date as 시작일,
    p.end_date as 종료일,
    p.contract_amount as 계약금액,
    sr.name as 영업담당
FROM projects p
LEFT JOIN customers c ON p.customer_id = c.id
LEFT JOIN resources sr ON p.sales_resource_id = sr.id;
```

### 프로젝트 투입 현황
```sql
SELECT
    p.project_name as 프로젝트,
    r.name as 인력,
    role.code_name as 역할,
    pr.allocation_rate as 투입률,
    pr.start_date as 투입시작,
    pr.end_date as 투입종료
FROM project_resources pr
JOIN projects p ON pr.project_id = p.id
JOIN resources r ON pr.resource_id = r.id
LEFT JOIN codes role ON pr.role_id = role.id;
```

---

## 코드 테이블 조회

### 카테고리별 코드 조회
```sql
-- 직급 코드 조회
SELECT c.code_value, c.code_name, c.sort_order
FROM codes c
JOIN categories cat ON c.category_id = cat.id
WHERE cat.category_name = '직급' AND c.is_active = true
ORDER BY c.sort_order;

-- 프로젝트 역할 코드 조회
SELECT c.code_value, c.code_name
FROM codes c
JOIN categories cat ON c.category_id = cat.id
WHERE cat.category_name = '프로젝트역할' AND c.is_active = true
ORDER BY c.sort_order;
```

### 주요 카테고리
| category_name | 설명 | 사용처 |
|---------------|------|--------|
| 직급 | 사원, 대리, 과장 등 | resources.position_id |
| 프로젝트역할 | PM, PL, 개발자 등 | project_resources.role_id |
| 기술등급 | 초급, 중급, 고급, 특급 | estimate_labors.grade_id |
| 수주확도 | 확정, 유력, 보통 | projects.winning_rate_id |
| 매출부서 | 1사업부, 2사업부 | projects.revenue_dept_id |
| 매출형태 | SI, SM, 상품 | projects.revenue_type_id |
| 휴가유형 | 연차, 반차, 경조사 | leave_requests.leave_type_id |
| 업종 | IT, 금융, 제조, 공공 | customers.industry_id |

---

## 주의사항

### 1. 한글 상태값
프로젝트, 휴가 등의 상태는 한글로 저장됩니다:
- 프로젝트: '준비', '진행', '종료', '보류'
- 휴가: '대기', '승인대기', '승인', '반려', '취소'
- 견적: '작성중', '제출', '승인', '반려', '취소'

### 2. 활성 상태 필터
대부분의 테이블에 `is_active` 컬럼이 있습니다:
```sql
WHERE is_active = true  -- 활성 데이터만 조회
```

### 3. 날짜 비교
PostgreSQL 날짜 함수 사용:
```sql
-- 올해
WHERE EXTRACT(YEAR FROM date_column) = EXTRACT(YEAR FROM CURRENT_DATE)

-- 이번 달
WHERE date_column >= DATE_TRUNC('month', CURRENT_DATE)
  AND date_column < DATE_TRUNC('month', CURRENT_DATE) + INTERVAL '1 month'

-- 최근 7일
WHERE date_column >= CURRENT_DATE - INTERVAL '7 days'
```

### 4. NULL 처리
외래키가 nullable인 경우 LEFT JOIN 사용:
```sql
LEFT JOIN customers c ON p.customer_id = c.id
```

### 5. 금액 포맷
금액은 정수(Integer) 또는 Numeric으로 저장:
```sql
-- 억 단위 변환
SELECT contract_amount / 100000000.0 as 억
```

---

## 복잡한 쿼리 예시

### 인력별 프로젝트 투입 현황 요약
```sql
SELECT
    r.name as 인력명,
    o.org_name as 소속,
    COUNT(DISTINCT pr.project_id) as 참여프로젝트수,
    COALESCE(SUM(pr.allocation_rate), 0) as 총투입률
FROM resources r
LEFT JOIN organizations o ON r.organization_id = o.id
LEFT JOIN project_resources pr ON r.id = pr.resource_id
    AND (pr.end_date IS NULL OR pr.end_date >= CURRENT_DATE)
LEFT JOIN projects p ON pr.project_id = p.id AND p.status = '진행'
WHERE r.is_active = true
GROUP BY r.id, r.name, o.org_name
ORDER BY 총투입률 DESC;
```

### 프로젝트 수익성 분석
```sql
SELECT
    p.project_name,
    p.contract_amount as 계약금액,
    COALESCE(SUM(pmr.revenue_amount), 0) as 인식매출,
    p.contract_amount - COALESCE(SUM(pmr.revenue_amount), 0) as 잔여매출
FROM projects p
LEFT JOIN project_monthly_revenues pmr ON p.id = pmr.project_id
WHERE p.status IN ('진행', '종료')
GROUP BY p.id, p.project_name, p.contract_amount
ORDER BY 잔여매출 DESC;
```

### 부서별 인력 및 프로젝트 현황
```sql
WITH dept_resources AS (
    SELECT o.id as org_id, o.org_name, COUNT(r.id) as resource_count
    FROM organizations o
    LEFT JOIN resources r ON o.id = r.organization_id AND r.is_active = true
    WHERE o.org_type = 'team'
    GROUP BY o.id, o.org_name
),
dept_projects AS (
    SELECT o.id as org_id, COUNT(DISTINCT pr.project_id) as project_count
    FROM organizations o
    LEFT JOIN resources r ON o.id = r.organization_id
    LEFT JOIN project_resources pr ON r.id = pr.resource_id
    LEFT JOIN projects p ON pr.project_id = p.id AND p.status = '진행'
    WHERE o.org_type = 'team'
    GROUP BY o.id
)
SELECT
    dr.org_name as 부서,
    dr.resource_count as 인원수,
    COALESCE(dp.project_count, 0) as 진행프로젝트수
FROM dept_resources dr
LEFT JOIN dept_projects dp ON dr.org_id = dp.org_id
ORDER BY dr.org_name;
```
