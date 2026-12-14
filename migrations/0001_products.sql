-- Grocery catalog.
-- Money is stored as INTEGER paise (1 rupee = 100 paise) so prices never lose
-- precision to floating point. The API converts to rupees.
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL COLLATE NOCASE,
    price_paise INTEGER NOT NULL CHECK (price_paise > 0),
    discount_price_paise INTEGER
        CHECK (
            discount_price_paise IS NULL
            OR (discount_price_paise > 0 AND discount_price_paise < price_paise)
        ),
    image_url TEXT,
    stock_quantity INTEGER NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
    unit TEXT NOT NULL,
    is_available INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS products_category_idx ON products(category);
CREATE INDEX IF NOT EXISTS products_availability_idx
    ON products(is_available, stock_quantity);
