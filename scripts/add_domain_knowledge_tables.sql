-- Migration script to add domain knowledge tables
-- Run this script against the APSLens system database (not target DB)

-- =============================================================================
-- Domain Glossary Table
-- =============================================================================
-- Stores domain-specific terminology, definitions, formulas, and business rules.
-- Used to inject domain knowledge into SQL generation prompts via RAG search.

CREATE TABLE IF NOT EXISTS domain_glossary (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    target_id UUID REFERENCES target_databases(id) ON DELETE CASCADE,
    term VARCHAR(100) NOT NULL,
    full_name VARCHAR(255),
    definition TEXT NOT NULL,
    category VARCHAR(50),
    formula TEXT,
    related_tables JSONB DEFAULT '[]'::jsonb,
    related_columns JSONB DEFAULT '[]'::jsonb,
    examples JSONB DEFAULT '[]'::jsonb,
    keywords JSONB DEFAULT '[]'::jsonb,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT uq_domain_glossary_target_term UNIQUE (target_id, term)
);

-- Indexes for domain_glossary
CREATE INDEX IF NOT EXISTS idx_domain_glossary_target_id ON domain_glossary(target_id);
CREATE INDEX IF NOT EXISTS idx_domain_glossary_term ON domain_glossary(term);
CREATE INDEX IF NOT EXISTS idx_domain_glossary_category ON domain_glossary(category);
CREATE INDEX IF NOT EXISTS idx_domain_glossary_is_active ON domain_glossary(is_active);

-- =============================================================================
-- Column Value Codes Table
-- =============================================================================
-- Stores the meaning/semantics of specific column values (code values).
-- Used to help LLM understand what coded values mean in context.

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
    CONSTRAINT uq_column_value_codes_target_table_column_value
        UNIQUE (target_id, table_name, column_name, code_value)
);

-- Indexes for column_value_codes
CREATE INDEX IF NOT EXISTS idx_column_value_codes_target_id ON column_value_codes(target_id);
CREATE INDEX IF NOT EXISTS idx_column_value_codes_table_name ON column_value_codes(table_name);
CREATE INDEX IF NOT EXISTS idx_column_value_codes_column_name ON column_value_codes(column_name);
CREATE INDEX IF NOT EXISTS idx_column_value_codes_is_active ON column_value_codes(is_active);

-- =============================================================================
-- Sample Data (Optional - commented out)
-- =============================================================================
-- Uncomment and modify to add sample data

-- INSERT INTO domain_glossary (target_id, term, full_name, definition, category, formula, keywords)
-- VALUES (
--     NULL,  -- or specific target_id
--     'RTF',
--     'Return To Forecast',
--     '주문(수요)이 납기 내에 생산완료될 수 있는 비율. 100%면 모든 주문이 제때 생산 가능함을 의미.',
--     'metric',
--     'SUM(생산가능수량) / SUM(주문수량) * 100',
--     '["납기", "생산완료", "forecast", "비율"]'::jsonb
-- );

-- INSERT INTO column_value_codes (target_id, table_name, column_name, code_value, display_name, description, sort_order)
-- VALUES
--     (NULL, 'rpt_psi', 'qty_category_id', 'BOH', 'Begin on Hand', '기초재고 - 기간 시작 시점의 재고량', 1),
--     (NULL, 'rpt_psi', 'qty_category_id', 'P', 'Production', '생산량 - 해당 기간 생산된 수량', 2),
--     (NULL, 'rpt_psi', 'qty_category_id', 'S', 'Sales', '판매량 - 해당 기간 판매된 수량', 3),
--     (NULL, 'rpt_psi', 'qty_category_id', 'I', 'Inventory', '재고량 - 기간 종료 시점의 재고량', 4);

SELECT 'Domain knowledge tables created successfully!' AS result;
