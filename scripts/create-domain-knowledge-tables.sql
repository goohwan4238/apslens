-- ============================================================================
-- Domain Knowledge Tables Creation and Korean Mapping Data
-- ============================================================================
-- 이 스크립트는 도메인 지식 테이블을 생성하고 한국어 매핑 데이터를 추가합니다.
-- 사용자가 "전자제품"이라고 질문하면 DB의 "Electronics"와 매칭됩니다.
-- ============================================================================

-- 1. domain_glossary 테이블 생성
CREATE TABLE IF NOT EXISTS domain_glossary (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    target_id UUID REFERENCES target_databases(id) ON DELETE CASCADE,
    term VARCHAR(100) NOT NULL,
    full_name VARCHAR(255),
    definition TEXT NOT NULL,
    category VARCHAR(50),
    formula TEXT,
    usage_guide TEXT,
    related_tables JSONB DEFAULT '[]'::jsonb,
    related_columns JSONB DEFAULT '[]'::jsonb,
    examples JSONB DEFAULT '[]'::jsonb,
    keywords JSONB DEFAULT '[]'::jsonb,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT uq_domain_glossary_target_term UNIQUE (target_id, term)
);

CREATE INDEX IF NOT EXISTS idx_domain_glossary_target_id ON domain_glossary(target_id);
CREATE INDEX IF NOT EXISTS idx_domain_glossary_term ON domain_glossary(term);
CREATE INDEX IF NOT EXISTS idx_domain_glossary_category ON domain_glossary(category);
CREATE INDEX IF NOT EXISTS idx_domain_glossary_is_active ON domain_glossary(is_active);

-- 2. column_value_codes 테이블 생성
CREATE TABLE IF NOT EXISTS column_value_codes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    target_id UUID REFERENCES target_databases(id) ON DELETE CASCADE,
    table_name VARCHAR(100) NOT NULL,
    column_name VARCHAR(100) NOT NULL,
    code_value VARCHAR(100) NOT NULL,
    display_name VARCHAR(200),
    description TEXT,
    sort_order INTEGER DEFAULT 0,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT uq_column_value_codes_target_table_column_value UNIQUE (target_id, table_name, column_name, code_value)
);

CREATE INDEX IF NOT EXISTS idx_column_value_codes_target_id ON column_value_codes(target_id);
CREATE INDEX IF NOT EXISTS idx_column_value_codes_table_name ON column_value_codes(table_name);
CREATE INDEX IF NOT EXISTS idx_column_value_codes_column_name ON column_value_codes(column_name);
CREATE INDEX IF NOT EXISTS idx_column_value_codes_is_active ON column_value_codes(is_active);

-- ============================================================================
-- 3. products.category 한국어 매핑 데이터 추가
-- ============================================================================
-- target_id가 NULL이면 전역 설정으로 모든 타겟 데이터베이스에 적용됩니다.

INSERT INTO column_value_codes (table_name, column_name, code_value, display_name, description, sort_order)
VALUES
    ('products', 'category', 'Electronics', '전자제품', '전자기기 및 IT 제품 (스마트폰, 노트북, 태블릿 등)', 1),
    ('products', 'category', 'Clothing', '의류', '패션 의류 제품 (셔츠, 바지, 원피스 등)', 2),
    ('products', 'category', 'Home', '가정용품', '가정용 생활용품 (가전, 주방용품, 인테리어 등)', 3),
    ('products', 'category', 'Food', '식품', '식료품 및 음료 (과자, 음료, 식재료 등)', 4),
    ('products', 'category', 'Sports', '스포츠', '스포츠 용품 및 아웃도어 제품', 5)
ON CONFLICT (target_id, table_name, column_name, code_value) DO UPDATE
SET
    display_name = EXCLUDED.display_name,
    description = EXCLUDED.description,
    sort_order = EXCLUDED.sort_order,
    updated_at = NOW();

-- ============================================================================
-- 4. customers.city 한국어 매핑 데이터 추가 (보너스)
-- ============================================================================

INSERT INTO column_value_codes (table_name, column_name, code_value, display_name, description, sort_order)
VALUES
    ('customers', 'city', 'Seoul', '서울', '서울특별시', 1),
    ('customers', 'city', 'Busan', '부산', '부산광역시', 2),
    ('customers', 'city', 'Incheon', '인천', '인천광역시', 3),
    ('customers', 'city', 'Daegu', '대구', '대구광역시', 4),
    ('customers', 'city', 'Gwangju', '광주', '광주광역시', 5),
    ('customers', 'city', 'Daejeon', '대전', '대전광역시', 6),
    ('customers', 'city', 'Ulsan', '울산', '울산광역시', 7),
    ('customers', 'city', 'Sejong', '세종', '세종특별자치시', 8),
    ('customers', 'city', 'Suwon', '수원', '경기도 수원시', 9),
    ('customers', 'city', 'Goyang', '고양', '경기도 고양시', 10)
ON CONFLICT (target_id, table_name, column_name, code_value) DO UPDATE
SET
    display_name = EXCLUDED.display_name,
    description = EXCLUDED.description,
    sort_order = EXCLUDED.sort_order,
    updated_at = NOW();

-- ============================================================================
-- 5. orders.status 한국어 매핑 데이터 추가 (보너스)
-- ============================================================================

INSERT INTO column_value_codes (table_name, column_name, code_value, display_name, description, sort_order)
VALUES
    ('orders', 'status', 'pending', '대기중', '주문 접수됨, 처리 대기 중', 1),
    ('orders', 'status', 'processing', '처리중', '주문 처리 진행 중', 2),
    ('orders', 'status', 'shipped', '배송중', '상품 발송됨, 배송 중', 3),
    ('orders', 'status', 'delivered', '배송완료', '고객에게 배송 완료', 4),
    ('orders', 'status', 'cancelled', '취소됨', '주문 취소됨', 5)
ON CONFLICT (target_id, table_name, column_name, code_value) DO UPDATE
SET
    display_name = EXCLUDED.display_name,
    description = EXCLUDED.description,
    sort_order = EXCLUDED.sort_order,
    updated_at = NOW();

-- ============================================================================
-- 6. 도메인 용어집 데이터 추가
-- ============================================================================

INSERT INTO domain_glossary (term, full_name, definition, category, keywords, related_tables)
VALUES
    ('매출', 'Revenue/Sales', '상품 판매로 발생한 총 수익. 주문금액의 합계로 계산됩니다.', 'metric',
     '["매출액", "판매액", "수익", "revenue", "sales"]'::jsonb,
     '["orders", "order_items"]'::jsonb),

    ('주문', 'Order', '고객이 상품을 구매하기 위해 요청한 거래 단위입니다.', 'concept',
     '["주문건", "오더", "order", "purchase"]'::jsonb,
     '["orders", "order_items"]'::jsonb),

    ('고객', 'Customer', '상품을 구매하는 사람 또는 기업입니다.', 'concept',
     '["구매자", "바이어", "customer", "buyer", "client"]'::jsonb,
     '["customers", "orders"]'::jsonb),

    ('상품', 'Product', '판매되는 물품 또는 서비스입니다.', 'concept',
     '["제품", "품목", "product", "item", "goods"]'::jsonb,
     '["products", "order_items"]'::jsonb),

    ('카테고리', 'Category', '상품을 분류하는 기준입니다. (전자제품, 의류, 가정용품, 식품, 스포츠)', 'concept',
     '["분류", "종류", "category", "type", "전자제품", "의류", "가정용품", "식품", "스포츠"]'::jsonb,
     '["products"]'::jsonb),

    ('평균주문금액', 'Average Order Value', '주문 1건당 평균 금액. 총 매출 / 주문건수로 계산됩니다.', 'metric',
     '["AOV", "객단가", "평균구매금액", "average order"]'::jsonb,
     '["orders"]'::jsonb)
ON CONFLICT (target_id, term) DO UPDATE
SET
    full_name = EXCLUDED.full_name,
    definition = EXCLUDED.definition,
    category = EXCLUDED.category,
    keywords = EXCLUDED.keywords,
    related_tables = EXCLUDED.related_tables,
    updated_at = NOW();

-- ============================================================================
-- 확인 쿼리
-- ============================================================================

SELECT '=== Column Value Codes ===' as info;
SELECT table_name, column_name, code_value, display_name FROM column_value_codes ORDER BY table_name, column_name, sort_order;

SELECT '=== Domain Glossary ===' as info;
SELECT term, full_name, category FROM domain_glossary ORDER BY term;
