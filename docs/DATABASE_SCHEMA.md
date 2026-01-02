# VMS Works Database Schema

Text-to-SQL을 위한 데이터베이스 스키마 문서입니다.

## 목차

1. [ER 다이어그램](#er-다이어그램)
2. [도메인별 테이블 상세](#도메인별-테이블-상세)
3. [테이블 관계 요약](#테이블-관계-요약)
4. [Text-to-SQL 가이드](#text-to-sql-가이드)

---

## ER 다이어그램

### 핵심 도메인 관계도

```mermaid
erDiagram
    %% ===== USER & ORGANIZATION DOMAIN =====
    users ||--o| resources : "1:1 연결"
    users ||--o{ user_permissions : "권한 보유"
    users ||--o{ notifications : "알림 수신"
    users ||--o{ work_entries : "작업 기록"

    organizations ||--o{ resources : "소속"
    organizations ||--o| organizations : "상위 조직"

    %% ===== PROJECT DOMAIN =====
    projects ||--o{ project_resources : "투입 인력"
    projects ||--o{ project_histories : "변경 이력"
    projects ||--o{ project_monthly_revenues : "월별 매출"
    projects ||--o{ work_entries : "작업 실적"
    projects ||--o{ estimates : "견적"
    projects ||--o| projects : "상위 프로젝트"
    projects }o--|| customers : "고객사"

    resources ||--o{ project_resources : "프로젝트 투입"
    resources ||--o{ attendance_records : "출퇴근"
    resources ||--o{ leave_requests : "휴가 신청"
    resources ||--o{ support_requests : "경영지원 요청"
    resources }o--|| codes : "직급"

    %% ===== ESTIMATE DOMAIN =====
    estimates ||--o{ estimate_labors : "인력 항목"
    estimates ||--o{ estimate_licenses : "라이선스 항목"
    estimate_labors ||--o{ estimate_labor_months : "월별 투입"

    %% ===== APPROVAL DOMAIN =====
    approval_requests ||--o{ approval_steps : "결재 단계"
    approval_requests ||--o{ approval_attachments : "첨부 파일"
    approval_templates ||--o{ approval_template_steps : "템플릿 단계"

    %% ===== SUPPORT REQUEST DOMAIN =====
    support_requests ||--o{ support_request_history : "처리 이력"
    support_request_types ||--o{ support_requests : "요청 유형"

    %% ===== PERMISSION DOMAIN =====
    permission_groups ||--o{ menu_permissions : "메뉴 권한"
    permission_groups ||--o{ user_permissions : "사용자 권한"
    menu_items ||--o{ menu_permissions : "메뉴별 권한"

    %% ===== CODE DOMAIN =====
    categories ||--o{ codes : "코드 목록"
    codes ||--o| codes : "상위 코드"
```

### 상세 테이블 구조도

```mermaid
erDiagram
    users {
        int id PK
        string username UK
        string email UK
        string password_hash
        string name
        boolean is_active
        boolean is_admin
        datetime created_at
        datetime last_login
    }

    resources {
        int id PK
        string name
        int organization_id FK
        int position_id FK
        int user_id FK,UK
        string employee_number UK
        date join_date
        string email
        boolean is_active
        int approver_id FK
    }

    organizations {
        int id PK
        string org_code UK
        string org_name
        string org_type
        int parent_org_id FK
        int manager_resource_id FK
        boolean is_active
    }

    projects {
        int id PK
        int parent_project_id FK
        string project_code UK
        string project_name
        int customer_id FK
        string project_type
        date start_date
        date end_date
        string status
        int estimated_amount
        int contract_amount
        int sales_resource_id FK
        int winning_rate_id FK
        int revenue_dept_id FK
        int revenue_type_id FK
    }

    project_resources {
        int id PK
        int project_id FK
        int resource_id FK
        int role_id FK
        date start_date
        date end_date
        int allocation_rate
    }

    customers {
        int id PK
        string customer_code UK
        string customer_name
        int industry_id FK
        boolean is_active
    }

    codes {
        int id PK
        int category_id FK
        string code_value
        string code_name
        int sort_order
        boolean is_active
        int parent_code_id FK
    }

    categories {
        int id PK
        string category_name UK
        string description
        int parent_category_id FK
    }
```

---

## 도메인별 테이블 상세

### 1. 사용자 및 조직 (User & Organization)

#### users (사용자)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| username | String(80) | UK | 로그인 ID | 'admin' |
| email | String(120) | UK | 이메일 | 'admin@vms.com' |
| password_hash | String(255) | | 암호화된 비밀번호 | |
| name | String(100) | | 사용자명 | '홍길동' |
| is_active | Boolean | | 활성 상태 | true |
| is_admin | Boolean | | 관리자 여부 | false |
| created_at | DateTime | | 생성일시 | |
| last_login | DateTime | | 최종 로그인 | |

**주요 관계:**
- `resources`: 1:1 (user_id)
- `user_permissions`: 1:N (권한 그룹 연결)
- `notifications`: 1:N (알림)

---

#### resources (인력/직원)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| name | String(50) | | 이름 | '김철수' |
| organization_id | Integer | FK | 소속 조직 ID | 3 |
| position_id | Integer | FK | 직급 코드 ID | 15 |
| user_id | Integer | FK,UK | 연결된 사용자 ID | 1 |
| employee_number | String(20) | UK | 사번 | 'VMS-2023-001' |
| join_date | Date | | 입사일 | '2023-03-01' |
| email | String(100) | | 이메일 | |
| phone | String(20) | | 전화번호 | |
| is_active | Boolean | | 재직 상태 | true |
| approver_id | Integer | FK | 결재자 ID (self) | 2 |

**주요 관계:**
- `users`: 1:1 (계정 연결)
- `organizations`: N:1 (소속 조직)
- `codes`: N:1 (직급 - position_id)
- `project_resources`: 1:N (프로젝트 투입)
- `attendance_records`: 1:N (출퇴근 기록)
- `leave_requests`: 1:N (휴가 신청)

---

#### organizations (조직)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| org_code | String(20) | UK | 조직 코드 | 'DEV-TEAM1' |
| org_name | String(100) | | 조직명 | '개발1팀' |
| org_type | String(20) | | 유형 | 'team' |
| parent_org_id | Integer | FK | 상위 조직 ID | 2 |
| manager_resource_id | Integer | FK | 조직장 ID | 5 |
| is_active | Boolean | | 활성 상태 | true |

**org_type 값:** company, division, dept, team, part

---

### 2. 프로젝트 (Project)

#### projects (프로젝트)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| parent_project_id | Integer | FK | 상위 프로젝트 ID | null |
| project_code | String(20) | UK | 프로젝트 코드 | 'P2024-001' |
| project_name | String(100) | | 프로젝트명 | 'ABC 시스템 구축' |
| customer_id | Integer | FK | 고객사 ID | 5 |
| client_code | String(50) | | 고객 코드 (레거시) | 'ABC' |
| project_type | String(20) | | 유형 | '신규구축' |
| start_date | Date | | 시작일 | '2024-01-01' |
| end_date | Date | | 종료일 | '2024-12-31' |
| status | String(20) | | 상태 | '진행' |
| estimated_amount | Integer | | 예상 금액 | 100000000 |
| contract_amount | Integer | | 계약 금액 | 95000000 |
| sales_resource_id | Integer | FK | 영업담당자 ID | 3 |
| winning_rate_id | Integer | FK | 수주확도 코드 ID | 20 |
| revenue_dept_id | Integer | FK | 매출부서 코드 ID | 25 |
| revenue_type_id | Integer | FK | 매출형태 코드 ID | 30 |

**project_type 값:** 신규구축, 유지보수, 운영, 컨설팅
**status 값:** 준비, 진행, 종료, 보류

---

#### project_resources (프로젝트 투입 인력)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| project_id | Integer | FK | 프로젝트 ID | 1 |
| resource_id | Integer | FK | 인력 ID | 5 |
| role_id | Integer | FK | 역할 코드 ID | 40 |
| start_date | Date | | 투입 시작일 | '2024-01-15' |
| end_date | Date | | 투입 종료일 | '2024-06-30' |
| allocation_rate | Integer | | 투입률 (%) | 100 |

**UNIQUE 제약:** (project_id, resource_id, start_date)

---

#### project_monthly_revenues (월별 매출)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| project_id | Integer | FK | 프로젝트 ID | 1 |
| year | Integer | | 연도 | 2024 |
| month | Integer | | 월 | 3 |
| revenue_amount | Numeric | | 매출액 | 15000000 |
| is_confirmed | Boolean | | 확정 여부 | true |

---

### 3. 고객사 및 견적 (Customer & Estimate)

#### customers (고객사)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| customer_code | String(50) | UK | 고객 코드 | 'ABC-CORP' |
| customer_name | String(200) | | 고객사명 | 'ABC 주식회사' |
| industry_id | Integer | FK | 업종 코드 ID | 10 |
| is_active | Boolean | | 활성 상태 | true |

---

#### estimates (견적)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| project_id | Integer | FK | 프로젝트 ID | 1 |
| estimate_number | String(50) | UK | 견적번호 | 'EST-2024-001' |
| title | String(200) | | 제목 | 'ABC 시스템 견적서' |
| estimate_date | Date | | 견적일 | '2024-01-10' |
| start_date | Date | | 시작일 | '2024-02-01' |
| end_date | Date | | 종료일 | '2024-12-31' |
| status | String(20) | | 상태 | '승인' |
| labor_subtotal | Numeric | | 인건비 소계 | 80000000 |
| license_subtotal | Numeric | | 라이선스 소계 | 15000000 |
| total_amount | Numeric | | 총액 | 95000000 |
| profitability | Numeric | | 수익률 (%) | 25.5 |

**status 값:** 작성중, 제출, 승인, 반려, 취소

---

#### estimate_labors (견적 인력)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| estimate_id | Integer | FK | 견적 ID | 1 |
| resource_name | String(100) | | 인력명 | 'PM' |
| role_id | Integer | FK | 역할 코드 ID | 40 |
| grade_id | Integer | FK | 등급 코드 ID | 50 |
| monthly_rate | Numeric | | 월 단가 | 12000000 |
| total_months | Numeric | | 총 MM | 6.0 |
| subtotal | Numeric | | 소계 | 72000000 |

---

### 4. 근태 및 휴가 (Attendance & Leave)

#### attendance_records (출퇴근 기록)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| resource_id | Integer | FK | 인력 ID | 5 |
| work_date | Date | | 근무일 | '2024-03-15' |
| clock_in | DateTime | | 출근 시간 | '2024-03-15 09:00:00' |
| clock_out | DateTime | | 퇴근 시간 | '2024-03-15 18:00:00' |
| work_seconds | Integer | | 근무 시간(초) | 32400 |
| clock_in_type | String(20) | | 출근 유형 | 'manual' |

**clock_in_type 값:** manual, auto, external, admin
**UNIQUE 제약:** (resource_id, work_date)

---

#### leave_requests (휴가 신청)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| resource_id | Integer | FK | 신청자 ID | 5 |
| leave_type_id | Integer | FK | 휴가 유형 코드 ID | 60 |
| leave_form | String(20) | | 휴가 형태 | '전일차' |
| start_date | Date | | 시작일 | '2024-03-20' |
| end_date | Date | | 종료일 | '2024-03-21' |
| total_days | Numeric | | 사용 일수 | 2.0 |
| status | String(20) | | 상태 | '승인' |
| approver_id | Integer | FK | 결재자 ID | 2 |

**leave_form 값:** 전일차, 오전반차, 오후반차
**status 값:** 대기, 승인대기, 승인, 반려, 취소

---

#### work_entries (작업 실적)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| user_id | Integer | FK | 사용자 ID | 1 |
| project_id | Integer | FK | 프로젝트 ID | 1 |
| work_date | Date | | 작업일 | '2024-03-15' |
| work_hours | Float | | 작업 시간 | 8.0 |
| work_description | Text | | 작업 내용 | '기능 개발' |
| work_type_id | Integer | FK | 작업 유형 코드 ID | 70 |
| approval_status | String(20) | | 승인 상태 | 'approved' |

---

### 5. 경영지원 (Support Request)

#### support_request_types (요청 유형)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| type_code | String(50) | UK | 유형 코드 | 'CERT_EMPLOYMENT' |
| type_name | String(100) | | 유형명 | '재직증명서' |
| is_auto_process | Boolean | | 자동 처리 여부 | true |
| auto_action | String(50) | | 자동 처리 액션 | 'generate_pdf' |
| is_active | Boolean | | 활성 상태 | true |

---

#### support_requests (경영지원 요청)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| request_number | String(20) | UK | 요청번호 | 'SR-2025-00001' |
| requester_id | Integer | FK | 요청자 ID | 5 |
| request_type_id | Integer | FK | 요청 유형 ID | 1 |
| title | String(200) | | 제목 | '재직증명서 발급 요청' |
| status | String(20) | | 상태 | 'completed' |
| priority | String(20) | | 우선순위 | 'normal' |
| processor_id | Integer | FK | 처리자 ID | 2 |
| result_file_url | String(500) | | 결과 파일 URL | '/static/...' |

**status 값:** requested, processing, completed, rejected, cancelled
**priority 값:** low, normal, high, urgent

---

### 6. 결재 (Approval)

#### approval_requests (결재 요청)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| request_number | String(30) | UK | 요청번호 | 'AR-2025-0001' |
| agenda_type_id | Integer | FK | 안건 유형 ID | 1 |
| target_id | Integer | | 대상 ID (다형성) | 5 |
| requester_id | Integer | FK | 요청자 ID | 3 |
| status | String(20) | | 상태 | 'approved' |
| current_step | Integer | | 현재 단계 | 2 |
| total_steps | Integer | | 총 단계 | 3 |
| title | String(200) | | 제목 | '출장비 청구' |

**status 값:** pending, in_progress, approved, rejected, withdrawn

---

### 7. 권한 (Permission)

#### permission_groups (권한 그룹)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| name | String(100) | UK | 그룹명 | '관리자' |
| description | Text | | 설명 | '전체 메뉴 접근 가능' |
| is_system | Boolean | | 시스템 그룹 여부 | true |
| is_active | Boolean | | 활성 상태 | true |

---

#### menu_items (메뉴 항목)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| menu_code | String(50) | UK | 메뉴 코드 | 'projects.list' |
| menu_name | String(100) | | 메뉴명 | '프로젝트 목록' |
| menu_group | String(50) | | 메뉴 그룹 | 'projects' |
| parent_code | String(50) | | 상위 메뉴 코드 | 'projects' |
| route_endpoint | String(100) | | Flask 엔드포인트 | 'projects.list' |

---

### 8. 코드/카테고리 (Code/Category)

#### categories (카테고리)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 1 |
| category_name | String(50) | UK | 카테고리명 | '직급' |
| description | String(200) | | 설명 | '인력 직급 코드' |
| parent_category_id | Integer | FK | 상위 카테고리 ID | null |

---

#### codes (코드)
| 컬럼명 | 타입 | 키 | 설명 | 예시 |
|--------|------|-----|------|------|
| id | Integer | PK | 고유 ID | 15 |
| category_id | Integer | FK | 카테고리 ID | 1 |
| code_value | String(50) | | 코드 값 | 'SENIOR' |
| code_name | String(100) | | 코드명 | '시니어' |
| sort_order | Integer | | 정렬 순서 | 3 |
| is_active | Boolean | | 활성 상태 | true |
| parent_code_id | Integer | FK | 상위 코드 ID | null |

**UNIQUE 제약:** (category_id, code_value)

**주요 카테고리:**
- 직급 (position): 사원, 대리, 과장, 차장, 부장
- 프로젝트역할 (project_role): PM, PL, 개발자, 분석가
- 기술등급 (tech_grade): 초급, 중급, 고급, 특급
- 수주확도 (winning_rate): 확정, 유력, 보통, 미확정
- 매출부서 (revenue_dept): 1사업부, 2사업부
- 매출형태 (revenue_type): SI, SM, 상품
- 휴가유형 (leave_type): 연차, 반차, 경조사, 병가
- 업종 (industry): IT, 금융, 제조, 공공

---

## 테이블 관계 요약

### 핵심 관계

| 관계 | 설명 |
|------|------|
| `users` ↔ `resources` | 1:1 (user_id) - 사용자 계정과 인력 정보 연결 |
| `resources` → `organizations` | N:1 - 인력의 소속 조직 |
| `projects` → `customers` | N:1 - 프로젝트의 고객사 |
| `projects` ↔ `resources` | M:N via `project_resources` - 프로젝트 투입 인력 |
| `resources` → `codes` | N:1 (position_id) - 인력의 직급 |
| `projects` → `codes` | N:1 (winning_rate_id, revenue_dept_id 등) - 프로젝트 속성 |

### 자기 참조 관계

| 테이블 | FK 컬럼 | 설명 |
|--------|---------|------|
| `projects` | parent_project_id | 상위 프로젝트 |
| `organizations` | parent_org_id | 상위 조직 |
| `resources` | approver_id | 기본 결재자 |
| `codes` | parent_code_id | 상위 코드 |
| `categories` | parent_category_id | 상위 카테고리 |

### CASCADE 삭제 관계

- `projects` 삭제 시 → `project_resources`, `project_histories`, `project_monthly_revenues`, `work_entries` 삭제
- `estimates` 삭제 시 → `estimate_labors`, `estimate_licenses` 삭제
- `approval_requests` 삭제 시 → `approval_steps`, `approval_attachments` 삭제
- `support_requests` 삭제 시 → `support_request_history` 삭제

---

## Text-to-SQL 가이드

### 자주 사용되는 쿼리 패턴

#### 1. 프로젝트 관련

```sql
-- 진행 중인 프로젝트 목록
SELECT p.project_code, p.project_name, c.customer_name, p.contract_amount
FROM projects p
LEFT JOIN customers c ON p.customer_id = c.id
WHERE p.status = '진행';

-- 특정 인력이 투입된 프로젝트
SELECT p.project_name, pr.start_date, pr.end_date, pr.allocation_rate
FROM project_resources pr
JOIN projects p ON pr.project_id = p.id
JOIN resources r ON pr.resource_id = r.id
WHERE r.name = '홍길동';

-- 프로젝트별 투입 인력 수
SELECT p.project_name, COUNT(pr.id) as resource_count
FROM projects p
LEFT JOIN project_resources pr ON p.id = pr.project_id
GROUP BY p.id, p.project_name;
```

#### 2. 인력/조직 관련

```sql
-- 팀별 인력 목록
SELECT o.org_name, r.name, c.code_name as position
FROM resources r
JOIN organizations o ON r.organization_id = o.id
LEFT JOIN codes c ON r.position_id = c.id
WHERE r.is_active = true
ORDER BY o.org_name, c.sort_order;

-- 특정 조직의 모든 하위 조직 인력
WITH RECURSIVE org_tree AS (
    SELECT id FROM organizations WHERE org_code = 'DEV-TEAM1'
    UNION ALL
    SELECT o.id FROM organizations o
    JOIN org_tree ot ON o.parent_org_id = ot.id
)
SELECT r.name FROM resources r
WHERE r.organization_id IN (SELECT id FROM org_tree);
```

#### 3. 근태/휴가 관련

```sql
-- 특정 월의 출퇴근 기록
SELECT r.name, a.work_date, a.clock_in, a.clock_out, a.work_seconds/3600.0 as hours
FROM attendance_records a
JOIN resources r ON a.resource_id = r.id
WHERE EXTRACT(YEAR FROM a.work_date) = 2024
  AND EXTRACT(MONTH FROM a.work_date) = 3;

-- 올해 휴가 사용 현황
SELECT r.name, SUM(lr.total_days) as used_days
FROM leave_requests lr
JOIN resources r ON lr.resource_id = r.id
WHERE lr.status = '승인'
  AND EXTRACT(YEAR FROM lr.start_date) = 2024
GROUP BY r.id, r.name;
```

#### 4. 견적 관련

```sql
-- 프로젝트별 견적 현황
SELECT p.project_name, e.estimate_number, e.total_amount, e.status
FROM estimates e
JOIN projects p ON e.project_id = p.id
ORDER BY e.estimate_date DESC;

-- 견적별 인력 구성
SELECT e.estimate_number, el.resource_name, c.code_name as grade,
       el.monthly_rate, el.total_months, el.subtotal
FROM estimate_labors el
JOIN estimates e ON el.estimate_id = e.id
LEFT JOIN codes c ON el.grade_id = c.id;
```

#### 5. 코드 조회

```sql
-- 특정 카테고리의 코드 목록
SELECT c.code_value, c.code_name, c.sort_order
FROM codes c
JOIN categories cat ON c.category_id = cat.id
WHERE cat.category_name = '직급'
  AND c.is_active = true
ORDER BY c.sort_order;
```

### 한글 필드값 참조

| 테이블.컬럼 | 가능한 값 |
|-------------|----------|
| projects.status | '준비', '진행', '종료', '보류' |
| projects.project_type | '신규구축', '유지보수', '운영', '컨설팅' |
| leave_requests.status | '대기', '승인대기', '승인', '반려', '취소' |
| leave_requests.leave_form | '전일차', '오전반차', '오후반차' |
| estimates.status | '작성중', '제출', '승인', '반려', '취소' |
| support_requests.status | 'requested', 'processing', 'completed', 'rejected', 'cancelled' |
| approval_requests.status | 'pending', 'in_progress', 'approved', 'rejected', 'withdrawn' |
| organizations.org_type | 'company', 'division', 'dept', 'team', 'part' |

---

## 테이블 통계

| 도메인 | 테이블 수 | 주요 테이블 |
|--------|----------|-------------|
| 사용자/조직 | 3 | users, resources, organizations |
| 프로젝트 | 4 | projects, project_resources, project_histories, project_monthly_revenues |
| 고객/견적 | 7 | customers, estimates, estimate_labors, estimate_labor_months, estimate_licenses, labor_rates, labor_costs |
| 근태/휴가 | 4 | attendance_records, leave_requests, annual_leave_years, annual_leave_settings |
| 경영지원 | 4 | support_requests, support_request_types, support_request_history, certificate_templates |
| 결재 | 7 | approval_requests, approval_steps, approval_templates, approval_template_steps, approval_agenda_types, approval_attachments, approval_delegations |
| 권한 | 4 | permission_groups, user_permissions, menu_items, menu_permissions |
| 코드 | 2 | categories, codes |
| 알림 | 3 | notifications, push_subscriptions, user_notification_settings |
| VOC | 4 | voc_requests, voc_comments, voc_history, voc_settings |
| 기타 | 5+ | work_entries, releases, audit_logs, access_logs, etc. |

**총 테이블 수:** 약 45개
