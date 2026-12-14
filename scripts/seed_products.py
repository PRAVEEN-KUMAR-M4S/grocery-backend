"""Seed the product catalog with realistic sample data.

Safe to run many times: products are matched by name and skipped when they
already exist. This script is never imported by the application.

Run from the grocery_backend folder:

    ./venv/Scripts/python.exe -m scripts.seed_products
"""

import argparse
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from app.db.sqlite_client import get_sqlite_connection

# Stable ids: the same product keeps the same id across reseeds.
ID_NAMESPACE = uuid.UUID("2f5c8f6e-6f2a-4bde-9a6e-1f0f8a7c3b21")

# price and discount_price are rupees. One entry per product name.
PRODUCTS: list[dict] = [
    # Fruits
    {
        "name": "Banana Robusta",
        "description": "Naturally ripened Robusta bananas, rich in potassium.",
        "category": "Fruits",
        "price": 60.00,
        "discount_price": 54.00,
        "stock_quantity": 120,
        "unit": "dozen",
    },
    {
        "name": "Shimla Apple",
        "description": "Crisp and juicy apples from the Shimla orchards.",
        "category": "Fruits",
        "price": 180.00,
        "discount_price": 159.00,
        "stock_quantity": 60,
        "unit": "kg",
    },
    {
        "name": "Alphonso Mango",
        "description": "Sweet Alphonso mangoes, hand picked in season.",
        "category": "Fruits",
        "price": 450.00,
        "discount_price": 399.00,
        "stock_quantity": 25,
        "unit": "kg",
    },
    {
        "name": "Pomegranate",
        "description": "Deep red pomegranate seeds with a sweet, tart taste.",
        "category": "Fruits",
        "price": 140.00,
        "discount_price": None,
        "stock_quantity": 40,
        "unit": "kg",
    },
    {
        "name": "Seedless Grapes",
        "description": "Green seedless grapes, washed and ready to eat.",
        "category": "Fruits",
        "price": 95.00,
        "discount_price": 85.00,
        "stock_quantity": 50,
        "unit": "kg",
    },
    # Vegetables
    {
        "name": "Fresh Tomato",
        "description": "Firm, ripe tomatoes for curries, salads and chutney.",
        "category": "Vegetables",
        "price": 40.00,
        "discount_price": 34.00,
        "stock_quantity": 90,
        "unit": "kg",
    },
    {
        "name": "Onion",
        "description": "Everyday red onions with a strong, sharp flavour.",
        "category": "Vegetables",
        "price": 35.00,
        "discount_price": None,
        "stock_quantity": 150,
        "unit": "kg",
    },
    {
        "name": "Potato",
        "description": "All-purpose potatoes for boiling, frying and mashing.",
        "category": "Vegetables",
        "price": 30.00,
        "discount_price": 27.00,
        "stock_quantity": 200,
        "unit": "kg",
    },
    {
        "name": "Spinach Bunch",
        "description": "Tender green spinach leaves, cut this morning.",
        "category": "Vegetables",
        "price": 20.00,
        "discount_price": None,
        "stock_quantity": 70,
        "unit": "bunch",
    },
    {
        "name": "Green Capsicum",
        "description": "Crunchy green capsicum for stir fries and pizzas.",
        "category": "Vegetables",
        "price": 55.00,
        "discount_price": 49.00,
        "stock_quantity": 45,
        "unit": "kg",
    },
    # Dairy
    {
        "name": "Amul Gold Milk 500 ml",
        "description": "Full cream homogenised milk with 6 percent fat.",
        "category": "Dairy",
        "price": 34.00,
        "discount_price": None,
        "stock_quantity": 80,
        "unit": "ml",
    },
    {
        "name": "Amul Butter 500 g",
        "description": "Salted table butter made from fresh cream.",
        "category": "Dairy",
        "price": 285.00,
        "discount_price": 269.00,
        "stock_quantity": 35,
        "unit": "g",
    },
    {
        "name": "Fresh Paneer 200 g",
        "description": "Soft cottage cheese blocks, high in protein.",
        "category": "Dairy",
        "price": 95.00,
        "discount_price": 89.00,
        "stock_quantity": 30,
        "unit": "g",
    },
    {
        "name": "Curd 400 g",
        "description": "Thick set curd with live cultures, chilled.",
        "category": "Dairy",
        "price": 45.00,
        "discount_price": None,
        "stock_quantity": 55,
        "unit": "g",
    },
    # Snacks
    {
        "name": "Lay's Classic Salted 52 g",
        "description": "Crunchy potato chips with a light salt finish.",
        "category": "Snacks",
        "price": 20.00,
        "discount_price": None,
        "stock_quantity": 140,
        "unit": "pack",
    },
    {
        "name": "Parle-G Biscuits 800 g",
        "description": "Glucose biscuits, the classic chai companion.",
        "category": "Snacks",
        "price": 90.00,
        "discount_price": 82.00,
        "stock_quantity": 65,
        "unit": "g",
    },
    {
        "name": "Haldiram Bhujia 200 g",
        "description": "Spicy moth bean bhujia with a crisp bite.",
        "category": "Snacks",
        "price": 65.00,
        "discount_price": 59.00,
        "stock_quantity": 75,
        "unit": "g",
    },
    {
        "name": "Roasted Almonds 250 g",
        "description": "Dry roasted California almonds, no added salt.",
        "category": "Snacks",
        "price": 320.00,
        "discount_price": 299.00,
        "stock_quantity": 28,
        "unit": "g",
    },
    # Beverages
    {
        "name": "Tata Tea Premium 500 g",
        "description": "Strong Assam blend tea for milk chai.",
        "category": "Beverages",
        "price": 290.00,
        "discount_price": 265.00,
        "stock_quantity": 40,
        "unit": "g",
    },
    {
        "name": "Nescafe Classic 100 g",
        "description": "Pure instant coffee with a rich aroma.",
        "category": "Beverages",
        "price": 350.00,
        "discount_price": None,
        "stock_quantity": 22,
        "unit": "g",
    },
    {
        "name": "Real Orange Juice 1 litre",
        "description": "No added sugar orange juice, chilled pack.",
        "category": "Beverages",
        "price": 130.00,
        "discount_price": 115.00,
        "stock_quantity": 33,
        "unit": "litre",
    },
    {
        "name": "Coca-Cola 750 ml",
        "description": "Chilled fizzy cola in a family size bottle.",
        "category": "Beverages",
        "price": 45.00,
        "discount_price": None,
        "stock_quantity": 100,
        "unit": "ml",
    },
    # Rice and Grains
    {
        "name": "India Gate Basmati Rice 5 kg",
        "description": "Aged long grain basmati rice for biryani and pulao.",
        "category": "Rice and Grains",
        "price": 675.00,
        "discount_price": 629.00,
        "stock_quantity": 18,
        "unit": "kg",
    },
    {
        "name": "Toor Dal 1 kg",
        "description": "Unpolished split pigeon peas, quick to cook.",
        "category": "Rice and Grains",
        "price": 165.00,
        "discount_price": 155.00,
        "stock_quantity": 42,
        "unit": "kg",
    },
    {
        "name": "Whole Wheat Atta 5 kg",
        "description": "Stone ground chakki atta for soft rotis.",
        "category": "Rice and Grains",
        "price": 275.00,
        "discount_price": 255.00,
        "stock_quantity": 36,
        "unit": "kg",
    },
    {
        "name": "Quinoa 500 g",
        "description": "White quinoa, a high protein ancient grain.",
        "category": "Rice and Grains",
        "price": 240.00,
        "discount_price": None,
        "stock_quantity": 15,
        "unit": "g",
    },
    # Personal Care
    {
        "name": "Colgate Strong Teeth 200 g",
        "description": "Fluoride toothpaste for cavity protection.",
        "category": "Personal Care",
        "price": 120.00,
        "discount_price": 108.00,
        "stock_quantity": 50,
        "unit": "g",
    },
    {
        "name": "Dove Bathing Soap 100 g",
        "description": "Moisturising cream bar for dry skin.",
        "category": "Personal Care",
        "price": 65.00,
        "discount_price": None,
        "stock_quantity": 60,
        "unit": "g",
    },
    {
        "name": "Head & Shoulders Shampoo 340 ml",
        "description": "Anti-dandruff shampoo for daily use.",
        "category": "Personal Care",
        "price": 449.00,
        "discount_price": 399.00,
        "stock_quantity": 20,
        "unit": "ml",
    },
    {
        "name": "Dettol Handwash 750 ml",
        "description": "pH balanced liquid handwash refill pack.",
        "category": "Personal Care",
        "price": 199.00,
        "discount_price": 179.00,
        "stock_quantity": 25,
        "unit": "ml",
    },
]


def _product_id(name: str) -> str:
    return str(uuid.uuid5(ID_NAMESPACE, name))


def _image_url(name: str) -> str:
    return f"https://placehold.co/600x400/png?text={quote(name)}"


def seed(conn, *, verbose: bool = False) -> tuple[int, int]:
    """Insert missing products. Returns (inserted, skipped)."""
    inserted = skipped = 0
    timestamp = datetime.now(timezone.utc).isoformat()
    for item in PRODUCTS:
        cursor = conn.execute(
            """
            INSERT INTO products (
                id, name, description, category, price_paise,
                discount_price_paise, image_url, stock_quantity, unit,
                is_available, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(name) DO NOTHING
            """,
            (
                _product_id(item["name"]),
                item["name"],
                item["description"],
                item["category"],
                round(item["price"] * 100),
                round(item["discount_price"] * 100)
                if item["discount_price"] is not None
                else None,
                _image_url(item["name"]),
                item["stock_quantity"],
                item["unit"],
                timestamp,
                timestamp,
            ),
        )
        conn.commit()
        if cursor.rowcount:
            inserted += 1
            if verbose:
                print(f"  added   {item['name']}")
        else:
            skipped += 1
            if verbose:
                print(f"  exists  {item['name']}")
    return inserted, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed sample grocery products")
    parser.add_argument("--quiet", action="store_true", help="Print the summary only")
    args = parser.parse_args()

    with get_sqlite_connection() as conn:
        inserted, skipped = seed(conn, verbose=not args.quiet)
        total = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]

    print(
        f"Seed done: {inserted} inserted, {skipped} already present, "
        f"{total} products in the catalog."
    )


if __name__ == "__main__":
    main()
