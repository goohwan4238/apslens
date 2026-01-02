# VMS Works ER Diagram

데이터베이스 Entity-Relationship 다이어그램입니다.

## 전체 도메인 관계도

```mermaid
erDiagram
    %% ========================================
    %% USER & ORGANIZATION DOMAIN
    %% ========================================

    users ||--o| resources : "has profile"
    users ||--o{ user_permissions : "has permissions"
    users ||--o{ notifications : "receives"
    users ||--o{ work_entries : "creates"
    users ||--o{ voc_requests : "submits"

    organizations ||--o{ resources : "employs"
    organizations ||--o| organizations : "parent of"
    organizations }o--o| resources : "managed by"

    resources ||--o{ project_resources : "assigned to"
    resources ||--o{ attendance_records : "records"
    resources ||--o{ leave_requests : "requests"
    resources ||--o{ support_requests : "requests"
    resources ||--o| resources : "reports to"
    resources }o--|| codes : "has position"

    %% ========================================
    %% PROJECT DOMAIN
    %% ========================================

    projects ||--o{ project_resources : "has members"
    projects ||--o{ project_histories : "has history"
    projects ||--o{ project_monthly_revenues : "has revenues"
    projects ||--o{ work_entries : "has work logs"
    projects ||--o{ estimates : "has estimates"
    projects ||--o| projects : "child of"
    projects }o--o| customers : "for customer"
    projects }o--o| codes : "winning rate"
    projects }o--o| codes : "revenue dept"
    projects }o--o| codes : "revenue type"
    projects }o--o| resources : "sales rep"

    customers ||--o{ projects : "has projects"
    customers ||--o{ customer_labor_rates : "has rates"
    customers }o--o| codes : "industry"

    %% ========================================
    %% ESTIMATE DOMAIN
    %% ========================================

    estimates ||--o{ estimate_labors : "has labor items"
    estimates ||--o{ estimate_licenses : "has licenses"
    estimates }o--|| projects : "for project"
    estimates }o--o| resources : "sales person"
    estimates }o--o| users : "created by"

    estimate_labors ||--o{ estimate_labor_months : "has monthly"
    estimate_labors ||--o{ estimate_resources : "maps to"
    estimate_labors }o--|| codes : "role"
    estimate_labors }o--|| codes : "grade"

    labor_rates }o--|| codes : "grade"
    labor_costs }o--|| codes : "grade"

    %% ========================================
    %% ATTENDANCE & LEAVE DOMAIN
    %% ========================================

    leave_requests }o--|| resources : "requester"
    leave_requests }o--|| codes : "leave type"
    leave_requests }o--|| users : "approver"

    annual_leave_years }o--|| resources : "for resource"

    %% ========================================
    %% SUPPORT REQUEST DOMAIN
    %% ========================================

    support_request_types ||--o{ support_requests : "categorizes"
    support_request_types ||--o{ certificate_templates : "has templates"

    support_requests ||--o{ support_request_history : "has history"
    support_requests }o--|| resources : "requester"
    support_requests }o--o| resources : "processor"
    support_requests }o--|| support_request_types : "type"

    %% ========================================
    %% APPROVAL DOMAIN
    %% ========================================

    approval_agenda_types ||--o{ approval_templates : "has templates"
    approval_agenda_types ||--o{ approval_requests : "categorizes"

    approval_templates ||--o{ approval_template_steps : "has steps"

    approval_requests ||--o{ approval_steps : "has steps"
    approval_requests ||--o{ approval_attachments : "has files"
    approval_requests }o--|| users : "requester"
    approval_requests }o--o| approval_templates : "uses template"

    approval_steps }o--o| users : "processed by"
    approval_delegations }o--|| users : "delegator"
    approval_delegations }o--|| users : "delegate"

    %% ========================================
    %% PERMISSION DOMAIN
    %% ========================================

    permission_groups ||--o{ menu_permissions : "has menu access"
    permission_groups ||--o{ user_permissions : "assigned to users"

    menu_items ||--o{ menu_permissions : "access controlled"

    user_permissions }o--|| users : "for user"
    user_permissions }o--|| permission_groups : "in group"

    %% ========================================
    %% CODE DOMAIN
    %% ========================================

    categories ||--o{ codes : "contains"
    categories ||--o| categories : "parent of"

    codes ||--o| codes : "parent of"

    %% ========================================
    %% NOTIFICATION DOMAIN
    %% ========================================

    push_subscriptions }o--|| users : "for user"
    user_notification_settings ||--|| users : "for user"

    %% ========================================
    %% VOC DOMAIN
    %% ========================================

    voc_requests ||--o{ voc_comments : "has comments"
    voc_requests ||--o{ voc_history : "has history"
    voc_requests }o--|| users : "requester"
    voc_requests }o--o| users : "assignee"
```

---

## 핵심 테이블 상세 ERD

### 사용자/인력/조직 도메인

```mermaid
erDiagram
    users {
        int id PK
        string username UK "로그인 ID"
        string email UK "이메일"
        string password_hash "암호화 비밀번호"
        string name "사용자명"
        boolean is_active "활성 상태"
        boolean is_admin "관리자 여부"
        datetime created_at "생성일시"
        datetime last_login "최종 로그인"
        boolean email_verified "이메일 인증"
    }

    resources {
        int id PK
        string name "이름"
        int organization_id FK "소속 조직"
        int position_id FK "직급 코드"
        int user_id FK,UK "연결 사용자"
        string employee_number UK "사번"
        date join_date "입사일"
        string email "이메일"
        string phone "전화번호"
        boolean is_active "재직 상태"
        int approver_id FK "기본 결재자"
        numeric annual_leave_days "연차 일수"
    }

    organizations {
        int id PK
        string org_code UK "조직 코드"
        string org_name "조직명"
        string org_type "유형(company,division,dept,team,part)"
        int parent_org_id FK "상위 조직"
        int manager_resource_id FK "조직장"
        string cost_center "코스트센터"
        boolean is_active "활성 상태"
        int sort_order "정렬 순서"
    }

    users ||--o| resources : "has profile"
    resources }o--|| organizations : "belongs to"
    resources }o--o| resources : "reports to"
    organizations }o--o| organizations : "parent"
    organizations }o--o| resources : "manager"
```

### 프로젝트 도메인

```mermaid
erDiagram
    projects {
        int id PK
        int parent_project_id FK "상위 프로젝트"
        string project_code UK "프로젝트 코드"
        string project_name "프로젝트명"
        int customer_id FK "고객사"
        string project_type "유형(신규구축,유지보수,운영)"
        date start_date "시작일"
        date end_date "종료일"
        string status "상태(준비,진행,종료,보류)"
        int estimated_amount "예상금액"
        int contract_amount "계약금액"
        int sales_resource_id FK "영업담당1"
        int sales_resource2_id FK "영업담당2"
        int winning_rate_id FK "수주확도"
        int revenue_dept_id FK "매출부서"
        int revenue_type_id FK "매출형태"
    }

    project_resources {
        int id PK
        int project_id FK "프로젝트"
        int resource_id FK "인력"
        int role_id FK "역할"
        date start_date "투입시작"
        date end_date "투입종료"
        int allocation_rate "투입률(%)"
    }

    project_histories {
        int id PK
        int project_id FK "프로젝트"
        string field_changed "변경필드"
        text old_value "이전값"
        text new_value "새값"
        int changed_by FK "변경자"
        datetime changed_at "변경일시"
    }

    project_monthly_revenues {
        int id PK
        int project_id FK "프로젝트"
        int year "연도"
        int month "월"
        numeric revenue_amount "매출액"
        boolean is_confirmed "확정여부"
        string revenue_source "매출원천"
    }

    customers {
        int id PK
        string customer_code UK "고객코드"
        string customer_name "고객사명"
        int industry_id FK "업종"
        boolean is_active "활성상태"
    }

    projects ||--o{ project_resources : "has members"
    projects ||--o{ project_histories : "has history"
    projects ||--o{ project_monthly_revenues : "has revenues"
    projects }o--o| customers : "for"
    projects }o--o| projects : "parent"
```

### 견적 도메인

```mermaid
erDiagram
    estimates {
        int id PK
        int project_id FK "프로젝트"
        string estimate_number UK "견적번호"
        string title "제목"
        date estimate_date "견적일"
        date start_date "시작일"
        date end_date "종료일"
        string status "상태(작성중,제출,승인,반려)"
        numeric labor_subtotal "인건비소계"
        numeric license_subtotal "라이선스소계"
        numeric discount_rate "할인율"
        numeric total_amount "총액"
        numeric profitability "수익률"
        int created_by FK "작성자"
    }

    estimate_labors {
        int id PK
        int estimate_id FK "견적"
        string resource_name "인력명"
        int role_id FK "역할"
        int grade_id FK "등급"
        numeric monthly_rate "월단가"
        numeric total_months "총MM"
        numeric subtotal "소계"
        int sort_order "정렬순서"
    }

    estimate_labor_months {
        int id PK
        int estimate_labor_id FK "견적인력"
        int year "연도"
        int month "월"
        numeric allocation_rate "투입률"
    }

    estimate_licenses {
        int id PK
        int estimate_id FK "견적"
        string license_name "라이선스명"
        int quantity "수량"
        numeric unit_price "단가"
        numeric subtotal "소계"
    }

    labor_rates {
        int id PK
        int year "연도"
        int grade_id FK "등급"
        string rate_type "유형(SI,SM)"
        numeric monthly_rate "월단가"
    }

    estimates ||--o{ estimate_labors : "has"
    estimates ||--o{ estimate_licenses : "has"
    estimate_labors ||--o{ estimate_labor_months : "has monthly"
```

### 코드/카테고리 도메인

```mermaid
erDiagram
    categories {
        int id PK
        string category_name UK "카테고리명"
        string description "설명"
        int parent_category_id FK "상위카테고리"
    }

    codes {
        int id PK
        int category_id FK "카테고리"
        string code_value "코드값"
        string code_name "코드명"
        int sort_order "정렬순서"
        boolean is_active "활성상태"
        int parent_code_id FK "상위코드"
    }

    categories ||--o{ codes : "contains"
    categories }o--o| categories : "parent"
    codes }o--o| codes : "parent"
```

---

## 주요 카테고리/코드 예시

| category_name | code_value 예시 | code_name 예시 |
|---------------|-----------------|----------------|
| 직급 | STAFF, SENIOR, MANAGER | 사원, 대리, 과장 |
| 프로젝트역할 | PM, PL, DEV, BA | PM, PL, 개발자, 분석가 |
| 기술등급 | BEGINNER, INTERMEDIATE, ADVANCED, EXPERT | 초급, 중급, 고급, 특급 |
| 수주확도 | CONFIRMED, LIKELY, NORMAL, UNCERTAIN | 확정, 유력, 보통, 미확정 |
| 매출부서 | DIV1, DIV2, DIV3 | 1사업부, 2사업부, 3사업부 |
| 매출형태 | SI, SM, PRODUCT | SI, SM, 상품 |
| 휴가유형 | ANNUAL, HALF, FAMILY, SICK | 연차, 반차, 경조사, 병가 |
| 업종 | IT, FINANCE, MANUFACTURING, PUBLIC | IT, 금융, 제조, 공공 |

---

## 관계 유형 범례

| 기호 | 의미 |
|------|------|
| `\|\|--o{` | 1:N (one-to-many) |
| `\|\|--\|\|` | 1:1 (one-to-one) |
| `}o--\|\|` | N:1 (many-to-one) |
| `}o--o{` | M:N (many-to-many) |
| `}o--o\|` | N:0..1 (many to zero-or-one) |
| `\|\|--o\|` | 1:0..1 (one to zero-or-one) |
