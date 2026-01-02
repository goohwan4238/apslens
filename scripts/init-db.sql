-- APSLens Database Initialization Script
-- Creates sample tables for testing

-- Enable pgvector extension (for query history similarity search)
CREATE EXTENSION IF NOT EXISTS vector;

-- Sample schema for testing
-- E-commerce like structure

CREATE TABLE IF NOT EXISTS customers (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    phone VARCHAR(20),
    city VARCHAR(100),
    country VARCHAR(100) DEFAULT 'Korea',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE customers IS 'Customer information table';
COMMENT ON COLUMN customers.name IS 'Customer full name';
COMMENT ON COLUMN customers.email IS 'Customer email address (unique)';

CREATE TABLE IF NOT EXISTS products (
    id SERIAL PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    category VARCHAR(100),
    price DECIMAL(10, 2) NOT NULL,
    stock_quantity INTEGER DEFAULT 0,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE products IS 'Product catalog';
COMMENT ON COLUMN products.price IS 'Product price in KRW';
COMMENT ON COLUMN products.category IS 'Product category (Electronics, Clothing, Food, etc.)';

CREATE TABLE IF NOT EXISTS orders (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    order_date DATE NOT NULL DEFAULT CURRENT_DATE,
    status VARCHAR(20) DEFAULT 'pending',
    total_amount DECIMAL(12, 2),
    shipping_address TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE orders IS 'Customer orders';
COMMENT ON COLUMN orders.status IS 'Order status (pending, processing, shipped, delivered, cancelled)';

CREATE TABLE IF NOT EXISTS order_items (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    product_id INTEGER REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    subtotal DECIMAL(12, 2) GENERATED ALWAYS AS (quantity * unit_price) STORED
);

COMMENT ON TABLE order_items IS 'Individual items in each order';

-- Query history table for feedback learning
CREATE TABLE IF NOT EXISTS query_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id VARCHAR(100),
    user_query TEXT NOT NULL,
    generated_sql TEXT NOT NULL,
    execution_success BOOLEAN DEFAULT TRUE,
    result_count INTEGER DEFAULT 0,
    execution_time_ms INTEGER DEFAULT 0,
    llm_score FLOAT DEFAULT 0.0,
    user_rating INTEGER CHECK (user_rating BETWEEN 1 AND 5),
    user_comment TEXT,
    is_golden BOOLEAN DEFAULT FALSE,
    embedding vector(1536),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE query_history IS 'Query execution history for feedback learning';
CREATE INDEX idx_query_history_golden ON query_history(is_golden) WHERE is_golden = TRUE;
CREATE INDEX idx_query_history_embedding ON query_history USING ivfflat (embedding vector_cosine_ops);

-- Insert sample data
INSERT INTO customers (name, email, phone, city, country) VALUES
    ('김철수', 'kim.cs@email.com', '010-1234-5678', 'Seoul', 'Korea'),
    ('이영희', 'lee.yh@email.com', '010-2345-6789', 'Busan', 'Korea'),
    ('박민수', 'park.ms@email.com', '010-3456-7890', 'Incheon', 'Korea'),
    ('최지현', 'choi.jh@email.com', '010-4567-8901', 'Daegu', 'Korea'),
    ('정수연', 'jung.sy@email.com', '010-5678-9012', 'Seoul', 'Korea'),
    ('강동원', 'kang.dw@email.com', '010-6789-0123', 'Gwangju', 'Korea'),
    ('윤서연', 'yoon.sy@email.com', '010-7890-1234', 'Daejeon', 'Korea'),
    ('임재현', 'lim.jh@email.com', '010-8901-2345', 'Seoul', 'Korea'),
    ('한지민', 'han.jm@email.com', '010-9012-3456', 'Busan', 'Korea'),
    ('송민호', 'song.mh@email.com', '010-0123-4567', 'Seoul', 'Korea');

INSERT INTO products (name, category, price, stock_quantity, description) VALUES
    ('MacBook Pro 14', 'Electronics', 2990000, 50, 'Apple MacBook Pro 14-inch M3 chip'),
    ('iPhone 15 Pro', 'Electronics', 1550000, 100, 'Apple iPhone 15 Pro 256GB'),
    ('Samsung Galaxy S24', 'Electronics', 1350000, 80, 'Samsung Galaxy S24 Ultra'),
    ('Nike Air Max', 'Clothing', 189000, 200, 'Nike Air Max 운동화'),
    ('Adidas Ultraboost', 'Clothing', 229000, 150, 'Adidas Ultraboost 런닝화'),
    ('Sony WH-1000XM5', 'Electronics', 429000, 60, 'Sony 무선 노이즈캔슬링 헤드폰'),
    ('LG OLED TV 65', 'Electronics', 3200000, 30, 'LG OLED 65인치 TV'),
    ('Dyson V15', 'Home', 899000, 40, 'Dyson V15 무선청소기'),
    ('Nespresso Vertuo', 'Home', 299000, 70, 'Nespresso Vertuo 커피머신'),
    ('Uniqlo 패딩', 'Clothing', 129000, 300, 'Uniqlo 경량 패딩 자켓');

INSERT INTO orders (customer_id, order_date, status, total_amount, shipping_address) VALUES
    (1, '2024-01-15', 'delivered', 2990000, 'Seoul, Gangnam'),
    (2, '2024-01-16', 'delivered', 1550000, 'Busan, Haeundae'),
    (3, '2024-01-17', 'shipped', 418000, 'Incheon, Bupyeong'),
    (1, '2024-01-18', 'processing', 429000, 'Seoul, Gangnam'),
    (4, '2024-01-19', 'pending', 3200000, 'Daegu, Suseong'),
    (5, '2024-01-20', 'delivered', 1579000, 'Seoul, Mapo'),
    (6, '2024-01-21', 'shipped', 899000, 'Gwangju, Seo-gu'),
    (7, '2024-02-01', 'delivered', 189000, 'Daejeon, Yuseong'),
    (8, '2024-02-02', 'processing', 2990000, 'Seoul, Songpa'),
    (9, '2024-02-03', 'delivered', 558000, 'Busan, Suyeong'),
    (10, '2024-02-04', 'pending', 1350000, 'Seoul, Jongno'),
    (1, '2024-02-05', 'delivered', 229000, 'Seoul, Gangnam'),
    (2, '2024-02-06', 'shipped', 299000, 'Busan, Haeundae'),
    (3, '2024-02-07', 'delivered', 129000, 'Incheon, Bupyeong'),
    (5, '2024-02-08', 'processing', 1550000, 'Seoul, Mapo');

INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES
    (1, 1, 1, 2990000),
    (2, 2, 1, 1550000),
    (3, 4, 1, 189000),
    (3, 5, 1, 229000),
    (4, 6, 1, 429000),
    (5, 7, 1, 3200000),
    (6, 2, 1, 1550000),
    (6, 10, 1, 129000),
    (7, 8, 1, 899000),
    (8, 4, 1, 189000),
    (9, 1, 1, 2990000),
    (10, 6, 1, 429000),
    (10, 10, 1, 129000),
    (11, 3, 1, 1350000),
    (12, 5, 1, 229000),
    (13, 9, 1, 299000),
    (14, 10, 1, 129000),
    (15, 2, 1, 1550000);

-- Create helpful views
CREATE OR REPLACE VIEW customer_order_summary AS
SELECT
    c.id as customer_id,
    c.name as customer_name,
    c.city,
    COUNT(o.id) as total_orders,
    COALESCE(SUM(o.total_amount), 0) as total_spent
FROM customers c
LEFT JOIN orders o ON c.id = o.customer_id
GROUP BY c.id, c.name, c.city;

COMMENT ON VIEW customer_order_summary IS 'Summary of customer orders and total spending';

CREATE OR REPLACE VIEW product_sales_summary AS
SELECT
    p.id as product_id,
    p.name as product_name,
    p.category,
    p.price,
    COALESCE(SUM(oi.quantity), 0) as total_sold,
    COALESCE(SUM(oi.subtotal), 0) as total_revenue
FROM products p
LEFT JOIN order_items oi ON p.id = oi.product_id
GROUP BY p.id, p.name, p.category, p.price;

COMMENT ON VIEW product_sales_summary IS 'Summary of product sales and revenue';

ANALYZE;
