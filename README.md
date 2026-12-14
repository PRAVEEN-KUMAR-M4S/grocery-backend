# Grocery Backend

FastAPI + SQLite backend for a grocery app. This document covers authentication,
the product catalog, the cart, orders and Razorpay payments.

Status: all planned modules are complete. Products, cart, orders, payment
orders, signature verification and the webhook all have tests.

---

## 1. Layers

| Layer | Folder | Responsibility |
| --- | --- | --- |
| Routers | `app/routers/` | HTTP paths, query params, status codes, auth dependencies |
| Schemas | `app/schemas/` | Request validation and response shape (Pydantic) |
| Services | `app/services/` | Business rules (duplicates, discounts, totals) |
| Repositories | `app/repositories/` | SQL only; no HTTP, no business rules |
| Core | `app/core/` | Config, JWT, passwords, money helpers, error helpers |
| Database | `app/db/` | Connection, migrations runner |

A request flows: **router -> service -> repository -> SQLite**, and the
response flows back as schemas. Each layer only talks to the layer below it.

Why this matters: when cart and orders arrive, they reuse the same product
service instead of copying SQL. When you swap SQLite for PostgreSQL, only the
repository and `app/db/` change.

## 2. Folder structure

```
grocery_backend/
  app/
    app.py                 FastAPI app, CORS, routers
    core/
      config.py            Settings from .env
      passwords.py         scrypt hashing
      tokens.py            JWT create/decode
      security.py          get_current_user, get_current_admin
      money.py             rupees <-> paise
      errors.py            db_errors() -> 502 instead of 500
    db/sqlite_client.py    Connection + migration runner
    core/
      razorpay.py          Razorpay HTTP client (secret stays here)
    repositories/
      products.py          Product SQL
      cart.py              Cart SQL
      orders.py            Order SQL (no commits; service owns the transaction)
      payments.py          Payment SQL
    routers/
      auth.py              /auth/*
      products.py          /products/*
      cart.py              /cart/*
      orders.py            /orders/*
      payments.py          create payment, verify, webhook
    schemas/
      auth.py, common.py, product.py, cart.py, order.py, payment.py
    services/
      users.py             User SQL and helpers
      products.py          Product rules
      cart.py              Cart price/stock rules
      orders.py            Checkout, stock, snapshots
      payments.py          Razorpay order creation
  migrations/
    0000_users.sql
    0001_products.sql
    0002_users_is_admin.sql
    0003_cart.sql
    0004_orders.sql
    0005_payments.sql
  scripts/
    seed_products.py       Sample catalog (idempotent)
    make_admin.py          Grant admin rights
  tests/
    conftest.py
    test_products.py
  main.py                  uvicorn entry point
  requirements.txt
```

## 3. Database and migrations

This project uses plain `sqlite3` with SQLAlchemy-free code, so **Alembic does
not apply**. Alembic manages SQLAlchemy metadata; it would not help here.
The equivalent is a tiny migration runner in `app/db/sqlite_client.py`:

1. It creates `schema_migrations(name, applied_at)`.
2. It runs every `migrations/*.sql` file once, in name order.
3. It records each file so a restart or a new connection does not repeat it.

To add a table later, add `migrations/0003_cart.sql`. Do not edit an applied
file: databases that already ran it will not run it again.

**Money is stored as integer paise** (`price_paise`). `10.50` rupees becomes
`1050`. Floating point rupees can lose a paisa, and Razorpay also expects paise.
The API converts at the edge, so clients still send and receive rupees.

### Product table

| Column | Notes |
| --- | --- |
| `id` | UUID |
| `name` | Unique, case-insensitive |
| `description` | Text |
| `category` | Text, case-insensitive, indexed |
| `price_paise` | Integer, > 0 |
| `discount_price_paise` | Nullable, must be below price (DB check + API validation) |
| `image_url` | Nullable |
| `stock_quantity` | Integer >= 0 |
| `unit` | kg, g, litre, ml, piece, dozen, bunch, pack |
| `is_available` | 0/1; admin can hide a product without deleting it |
| `created_at`, `updated_at` | ISO-8601 UTC strings |

`is_in_stock` in responses is computed: `is_available and stock_quantity > 0`.
Use it in the app rather than trusting the two raw flags.

### Cart tables (module 3)

```
users 1 ---- 1 carts 1 ---- * cart_items * ---- 1 products
```

| Table | Relationship | Why |
| --- | --- | --- |
| `carts` | 1-1 with `users` (`user_id` UNIQUE) | One live cart per user. Created on the first add, not at signup. |
| `cart_items` | many per cart, `product_id` -> products | One row per product with a quantity. `UNIQUE (cart_id, product_id)` stops duplicates. |

Both foreign keys use `ON DELETE CASCADE`: deleting a user removes the cart,
and deleting a product removes it from every cart. `PRAGMA foreign_keys = ON`
is set on each connection, so SQLite enforces this.

`cart_items` stores **no price**. The cart joins `products` on every read, so
the customer sees the current price. A frozen price snapshot belongs to
`order_items` (module 4), where the order record must not change later.

### Order tables (module 4)

```
users 1 ---- * orders 1 ---- * order_items * ---- 0..1 products
```

| Table | Relationship | Why |
| --- | --- | --- |
| `orders` | many per user | Status, total, delivery address, timestamps |
| `order_items` | many per order | A frozen copy of name, unit, price and quantity |

`orders.status` is `pending`, `paid` or `cancelled`. A new order starts as
`pending`; Razorpay (module 5) moves it to `paid` after the payment is checked.

`order_items.product_id` is **nullable** and uses `ON DELETE SET NULL`, so a
product can be deleted later and the order still shows what was bought. The
name, unit and price are copied at checkout because a product can be renamed or
repriced after the sale.

### Payment table (module 5)

| Table | Relationship | Why |
| --- | --- | --- |
| `payments` | 1-1 with `orders` (`order_id` UNIQUE) | Razorpay order id, payment id, signature, amount, status |

A row starts as `created` with the Razorpay order id. The payment id and
signature are empty until the customer pays. The verify endpoint or the webhook
fills them, after the signature check, and then moves `orders.status` to `paid`.

### Why this order of work

1. The order is saved as `pending` and the stock is already reduced.
2. The server asks Razorpay for a payment order for the exact total.
3. Flutter opens Checkout with the public key id.
4. The server checks the signature and the webhook, then marks the order paid.

A payment never changes the amount. It comes from `orders.total_paise`, which
was fixed at checkout.

Why snapshot name and price into `order_items`: a product can be renamed,
repriced or deleted later. The order must still show what the customer bought
and what they paid.

## 4. Setup

```bash
cd grocery_backend
cp .env.example .env          # then set JWT_SECRET
python -m venv venv           # skip if venv exists
./venv/Scripts/python.exe -m pip install -r requirements.txt   # Windows
# source venv/bin/activate && pip install -r requirements.txt  # macOS/Linux
```

Generate a secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Environment variables

| Name | Default | Meaning |
| --- | --- | --- |
| `APP_NAME` | Authentication API | Swagger title |
| `ENVIRONMENT` | development | Free-form label |
| `API_V1_PREFIX` | /api/v1 | Prefix for every router |
| `CORS_ORIGINS` | localhost:3000,localhost:5173 | Comma-separated list |
| `SQLITE_DB_PATH` | data/auth.db | SQLite file, relative to the start folder |
| `JWT_SECRET` | (required) | Signs access and refresh tokens |
| `JWT_ALGORITHM` | HS256 | JWT algorithm |
| `ACCESS_TOKEN_TTL_MINUTES` | 60 | Access token lifetime |
| `REFRESH_TOKEN_TTL_DAYS` | 30 | Refresh token lifetime |
| `RAZORPAY_KEY_ID` | (empty) | Public key id from the Razorpay dashboard |
| `RAZORPAY_KEY_SECRET` | (empty) | Secret key; server only, never in Flutter |
| `RAZORPAY_BASE_URL` | https://api.razorpay.com/v1 | Razorpay API base URL |
| `RAZORPAY_CURRENCY` | INR | Currency sent to Razorpay |
| `RAZORPAY_WEBHOOK_SECRET` | (empty) | Secret set in the Razorpay webhook settings |

With empty Razorpay keys the app still starts, and payment creation returns
`503`. Put the keys in `.env` and restart to enable payments. Never put the key
secret in Flutter or in a response.

## 5. Run, migrate, seed

Migrations run automatically on the first database connection, so a fresh
checkout needs no migration command.

```bash
cd grocery_backend
./venv/Scripts/python.exe main.py                          # http://127.0.0.1:8000/docs
./venv/Scripts/python.exe -m scripts.seed_products         # insert 30 products
./venv/Scripts/python.exe -m scripts.seed_products --quiet # summary only
./venv/Scripts/python.exe -m scripts.make_admin --email you@example.com
```

The seed is safe to run again: products are matched by name and skipped when
present. It is a separate script, never part of app startup.

## 6. Product API

Base path: `/api/v1/products`. Auth uses `Authorization: Bearer <access_token>`.

| Method | Path | Auth | Success |
| --- | --- | --- | --- |
| GET | `/products` | public | 200 |
| GET | `/products/search?q=` | public | 200 |
| GET | `/products/category/{category}` | public | 200 |
| GET | `/products/{product_id}` | public | 200 |
| POST | `/products` | admin | 201 |
| PUT | `/products/{product_id}` | admin | 200 |
| DELETE | `/products/{product_id}` | admin | 204 |

List parameters (all endpoints that return a page):

| Param | Default | Notes |
| --- | --- | --- |
| `page` | 1 | >= 1 |
| `page_size` | 20 | 1..100 |
| `sort` | newest | newest, name, price_asc, price_desc |
| `in_stock` | false | Only available products with stock > 0 |
| `category` | - | List endpoint only, case-insensitive |
| `q` | - | List endpoint only, search in name and description |

### Response shape

```json
{
  "items": [
    {
      "id": "3f1c...",
      "name": "Amul Gold Milk 500 ml",
      "description": "Full cream homogenised milk with 6 percent fat.",
      "category": "Dairy",
      "price": 34.0,
      "discount_price": null,
      "effective_price": 34.0,
      "image_url": "https://placehold.co/600x400/png?text=Amul%20Gold%20Milk%20500%20ml",
      "stock_quantity": 80,
      "unit": "ml",
      "is_available": true,
      "is_in_stock": true,
      "created_at": "2026-12-13T09:12:44.120783Z",
      "updated_at": "2026-12-13T09:12:44.120783Z"
    }
  ],
  "total": 30,
  "page": 1,
  "page_size": 20,
  "pages": 2
}
```

`effective_price` is `discount_price` when set, otherwise `price`. Cart and
orders will use this value.

### Create a product (admin)

```
POST /api/v1/products
Authorization: Bearer <admin token>
Content-Type: application/json

{
  "name": "Farm Eggs",
  "description": "Free range brown eggs, tray of 6.",
  "category": "Dairy",
  "price": 75.0,
  "discount_price": 69.0,
  "image_url": "https://placehold.co/600x400/png?text=Eggs",
  "stock_quantity": 40,
  "unit": "pack",
  "is_available": true
}
```

`201 Created` returns the full product.

### Update a product (admin)

Send only the fields that change. `null` clears an optional field:

```json
{ "discount_price": null, "stock_quantity": 25 }
```

The service checks the merged price/discount pair, so setting `price` below an
existing discount returns `422` instead of writing invalid data.

### Errors

| Status | When |
| --- | --- |
| 401 | Missing, expired or wrong-type token |
| 403 | Valid token but not an admin |
| 404 | Unknown product id |
| 409 | Product name already exists |
| 422 | Field validation failed (price, unit, discount, stock) |
| 502 | Database failure (details stay in the server log) |

## 7. Cart API

Base path: `/api/v1/cart`. **Every endpoint needs a bearer token.** The token
identifies the user, so a request can only read or change that user's cart.

| Method | Path | Success | Meaning |
| --- | --- | --- | --- |
| GET | `/cart` | 200 | Read the cart with totals |
| POST | `/cart/items` | 201 | Add a product; merges the quantity if it is already there |
| PUT | `/cart/items/{product_id}` | 200 | Set an exact quantity |
| DELETE | `/cart/items/{product_id}` | 204 | Remove one product |
| DELETE | `/cart` | 204 | Empty the cart |

### Add an item

```
POST /api/v1/cart/items
Authorization: Bearer <access token>
Content-Type: application/json

{ "product_id": "3f1c...", "quantity": 2 }
```

There is **no price field**. If a client sends one, the schema ignores it. The
price always comes from the product row. `discount_price` wins when it is set.

### Response shape

```json
{
  "id": "9b2e...",
  "items": [
    {
      "product_id": "3f1c...",
      "name": "Test Apples",
      "image_url": "https://placehold.co/600x400/png?text=Apples",
      "unit": "kg",
      "quantity": 2,
      "unit_price": 110.0,
      "line_total": 220.0,
      "stock_quantity": 25,
      "is_in_stock": true
    }
  ],
  "item_count": 1,
  "total_quantity": 2,
  "subtotal": 220.0,
  "updated_at": "2026-12-13T10:04:11.902311Z"
}
```

Every change returns the whole cart, so the app can redraw it without a second
request. Totals are computed in paise on the server and converted to rupees.

### Rules the server enforces

| Rule | Status | Detail |
| --- | --- | --- |
| Product must exist | 404 | `Product <id> not found` |
| Product must be available and in stock | 409 | `Product '<name>' is not available` |
| Quantity must fit the stock | 409 | `Only <n> left in stock` |
| One product, at most 99 units | 409 | `Quantity limit for one item is 99` |
| Quantity 1..99 | 422 | Pydantic / query validation |
| Item must be in the cart to change it | 404 | `Product <id> is not in the cart` |

If the stock falls after an item is added, the cart still shows the item with
`is_in_stock: false`. Order creation (module 4) checks stock again and blocks
the checkout, so a stale cart cannot sell stock the shop does not have.

## 8. Order API

Base path: `/api/v1/orders`. **Login required.** A user only sees their own
orders. An unknown id and another user's order both return `404`, so the API
does not reveal that an order exists.

| Method | Path | Success | Meaning |
| --- | --- | --- | --- |
| POST | `/orders` | 201 | Turn my cart into an order |
| GET | `/orders` | 200 | My orders, newest first (page, page_size) |
| GET | `/orders/{order_id}` | 200 | One of my orders |

### Place an order

```
POST /api/v1/orders
Authorization: Bearer <access token>
Content-Type: application/json

{
  "delivery": {
    "name": "Test User",
    "phone": "9876543210",
    "address": "12 MG Road, Bengaluru",
    "pincode": "560001"
  }
}
```

No prices and no totals in the body. The server reads the cart.

### Response shape

```json
{
  "id": "5d7a...",
  "status": "pending",
  "items": [
    {
      "product_id": "3f1c...",
      "name": "Test Apples",
      "unit": "kg",
      "quantity": 2,
      "unit_price": 110.0,
      "line_total": 220.0
    }
  ],
  "item_count": 1,
  "total_quantity": 2,
  "total": 220.0,
  "delivery": {
    "name": "Test User",
    "phone": "9876543210",
    "address": "12 MG Road, Bengaluru",
    "pincode": "560001"
  },
  "created_at": "2026-12-13T10:31:05.118420Z",
  "updated_at": "2026-12-13T10:31:05.118420Z"
}
```

### What checkout does, in one transaction

1. Read the cart and check every product is available with enough stock.
2. Copy name, unit, price and quantity into `order_items`.
3. Reduce `products.stock_quantity` with `WHERE stock_quantity >= ?`, so two
   checkouts cannot sell the same last unit.
4. Write the order and its items.
5. Empty the cart.
6. Commit once. Any failure rolls back all of it.

### Errors

| Status | When |
| --- | --- |
| 401 | Missing or invalid token |
| 409 | Cart is empty |
| 409 | Product is not available, out of stock, or has too little stock |
| 409 | Stock changed during checkout; retry |
| 404 | Unknown order, or an order that belongs to another user |
| 422 | Delivery name, phone, address or pincode failed validation |

Phone must be 10 to 15 digits, spaces, `+` or `-`. Pincode must be 6 digits.

## 9. Payment API

Base path: `/api/v1`. Login required. Only the order owner can pay for it.
Another user's order returns `404`, the same as an unknown order.

| Method | Path | Success | Meaning |
| --- | --- | --- | --- |
| POST | `/orders/{order_id}/payment` | 201 | Create a Razorpay order for my order |
| POST | `/orders/{order_id}/payment/verify` | 200 | Check the Checkout signature, mark paid |
| POST | `/payments/webhook` | 200 | Razorpay calls this after a payment |

### Response shape

```json
{
  "order_id": "5d7a...",
  "payment_id": "b21c...",
  "razorpay_key_id": "rzp_test_xxxxxxxx",
  "razorpay_order_id": "order_MvXy...",
  "amount": 220.0,
  "currency": "INR",
  "status": "created"
}
```

Flutter uses `razorpay_key_id` and `razorpay_order_id` to open Checkout. The key
secret is not in this response and must never be.

### Rules

| Rule | Status |
| --- | --- |
| No Razorpay keys on the server | 503 |
| Order is not `pending` | 409 |
| Razorpay refused the call or was unreachable | 502 |
| Unknown order, or another user's order | 404 |

The amount sent to Razorpay is `orders.total_paise`, so the client cannot change
it. One `payments` row exists per order: a retry returns the same Razorpay order
instead of creating a second one.

### Verify the payment (the app calls this)

After Checkout succeeds, Flutter has three values: `razorpay_order_id`,
`razorpay_payment_id` and `razorpay_signature`. Send them to the server:

```
POST /api/v1/orders/{order_id}/payment/verify
Authorization: Bearer <access token>
Content-Type: application/json

{
  "razorpay_order_id": "order_MvXy...",
  "razorpay_payment_id": "pay_MvXy...",
  "razorpay_signature": "<from Checkout>"
}
```

The server computes `HMAC-SHA256(key_secret, "order_id|payment_id")` and
compares it with the signature using a constant-time compare. Only on a match
does it write `payments.status = paid`, save the payment id and signature, and
set the order to `paid`. On a mismatch it returns `400` and writes nothing, so
an app cannot claim a payment it did not make.

Response:

```json
{
  "order_id": "5d7a...",
  "payment_id": "b21c...",
  "razorpay_payment_id": "pay_MvXy...",
  "payment_status": "paid",
  "order_status": "paid"
}
```

### Webhook (Razorpay calls this)

`POST /api/v1/payments/webhook` needs no login. Razorpay sends it even when the
app is closed, so the order is still marked paid.

1. Read the raw body and the `X-Razorpay-Signature` header.
2. Compute `HMAC-SHA256(RAZORPAY_WEBHOOK_SECRET, raw_body)` and compare.
3. On `payment.captured`, find the payment row by Razorpay order id and mark it
   and its order paid. `payment.failed` marks the payment failed, not the order.
4. Return `200` for a duplicate or an unknown order, so Razorpay stops retrying.

Set `RAZORPAY_WEBHOOK_SECRET` in `.env`, then add the webhook URL in the
Razorpay dashboard: `https://your-host/api/v1/payments/webhook`, with the
`payment.captured` and `payment.failed` events. During development, forward
localhost with a tunnel tool.

The route is safe to repeat: a duplicate event returns
`{"status": "ignored"}` and changes nothing.

## 10. Tests

```bash
cd grocery_backend
./venv/Scripts/python.exe -m pytest tests -q
```

The tests use a temporary SQLite file per test, so your `data/auth.db` is not
touched. Covered: pagination, details, 404, category filter, search (including
wildcard escaping), admin-only protection, create/update/delete, validation,
duplicate name, in-stock filter, seed idempotency, the cart (auth, empty cart,
backend price, quantity merge, stock and availability checks, set quantity,
remove, clear, validation, one cart per user), and orders (auth, checkout, price
snapshot, stock drop below the cart quantity, unavailable product, empty cart,
validation with blank delivery text, list and detail, privacy between users),
payments (auth, 503 when unconfigured, Razorpay order creation with amount in
paise, retry reuse, non-pending order, privacy, provider failure), signature
verification (good and bad signature, retry, missing payment, privacy) and the
webhook (unconfigured, valid captured event, duplicate, bad signature, unknown
order).

## 11. Try it in Swagger

1. Start the server and open `http://127.0.0.1:8000/docs`.
2. `POST /api/v1/auth/signup`, then copy `access_token`.
3. Click **Authorize**, paste the token, confirm.
4. Try `GET /api/v1/products` after seeding.
5. For admin routes, promote your account with `scripts/make_admin.py`, sign in
   again, and use the new token.

## 12. Next steps

All planned modules are built. To go further:

- Test the real Razorpay test-mode flow end to end with keys in `.env` and a
  tunnel for the webhook.
- Add an order cancel endpoint that restores stock.
- Add timestamps or a log table for webhook events if you need an audit trail.
- Write the Flutter side: cart, checkout, `openCheckout`, then call verify.
