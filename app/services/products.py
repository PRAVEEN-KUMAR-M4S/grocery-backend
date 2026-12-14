"""Product business rules: validation, duplicate names, response shape."""

import sqlite3
from decimal import Decimal, ROUND_HALF_UP

from app.core.money import to_paise, to_rupees
from app.repositories import products as products_repo
from app.schemas.product import ProductCreate, ProductOut, ProductPage, ProductUpdate

TWO_PLACES = Decimal("0.01")


class ProductNotFound(Exception):
    """No product with this id."""


class ProductExists(Exception):
    """Another product already uses this name."""


class InvalidProduct(Exception):
    """The submitted values break a catalog rule."""


def _money(amount: Decimal) -> Decimal:
    return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _clean_text(value: str, field: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise InvalidProduct(f"{field} cannot be empty")
    return cleaned


def to_out(row: dict) -> ProductOut:
    price = to_rupees(row["price_paise"])
    discount = to_rupees(row["discount_price_paise"])
    return ProductOut(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        category=row["category"],
        price=price,
        discount_price=discount,
        effective_price=discount if discount is not None else price,
        image_url=row["image_url"],
        stock_quantity=row["stock_quantity"],
        unit=row["unit"],
        is_available=bool(row["is_available"]),
        is_in_stock=bool(row["is_available"]) and row["stock_quantity"] > 0,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def get_product(client: sqlite3.Connection, product_id: str) -> ProductOut:
    row = products_repo.get(client, product_id)
    if row is None:
        raise ProductNotFound(product_id)
    return to_out(row)


def list_products(
    client: sqlite3.Connection,
    *,
    q: str | None,
    category: str | None,
    in_stock_only: bool,
    sort: str,
    page: int,
    page_size: int,
) -> ProductPage:
    rows, total = products_repo.list_products(
        client,
        q=q.strip() if q else None,
        category=category.strip() if category else None,
        in_stock_only=in_stock_only,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    pages = (total + page_size - 1) // page_size
    return ProductPage(
        items=[to_out(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


def create_product(client: sqlite3.Connection, payload: ProductCreate) -> ProductOut:
    name = _clean_text(payload.name, "name")
    price = _money(payload.price)
    discount = _money(payload.discount_price) if payload.discount_price else None
    if discount is not None and discount >= price:
        raise InvalidProduct("discount_price must be lower than price")

    if products_repo.get_by_name(client, name) is not None:
        raise ProductExists(name)

    row = products_repo.create(
        client,
        name=name,
        description=(payload.description or "").strip(),
        category=_clean_text(payload.category, "category"),
        price=to_paise(price),
        discount_price=to_paise(discount) if discount is not None else None,
        image_url=(payload.image_url or "").strip() or None,
        stock_quantity=payload.stock_quantity,
        unit=payload.unit.value,
        is_available=payload.is_available,
    )
    return to_out(row)


def update_product(
    client: sqlite3.Connection, product_id: str, payload: ProductUpdate
) -> ProductOut:
    current = products_repo.get(client, product_id)
    if current is None:
        raise ProductNotFound(product_id)

    changes = payload.model_dump(exclude_unset=True)

    if "name" in changes and changes["name"] is not None:
        name = _clean_text(changes["name"], "name")
        clash = products_repo.get_by_name(client, name)
        if clash is not None and clash["id"] != product_id:
            raise ProductExists(name)
        changes["name"] = name

    if "category" in changes and changes["category"] is not None:
        changes["category"] = _clean_text(changes["category"], "category")

    # Compare the merged price/discount pair, not just the sent fields.
    price_paise = (
        to_paise(_money(changes["price"]))
        if changes.get("price") is not None
        else current["price_paise"]
    )
    if "discount_price" in changes:
        discount_paise = (
            to_paise(_money(changes["discount_price"]))
            if changes["discount_price"] is not None
            else None
        )
    else:
        discount_paise = current["discount_price_paise"]

    if discount_paise is not None and discount_paise >= price_paise:
        raise InvalidProduct("discount_price must be lower than price")

    db_changes: dict = {}
    if "name" in changes:
        db_changes["name"] = changes["name"]
    if "description" in changes and changes["description"] is not None:
        db_changes["description"] = changes["description"].strip()
    if "category" in changes:
        db_changes["category"] = changes["category"]
    if "price" in changes and changes["price"] is not None:
        db_changes["price_paise"] = price_paise
    if "discount_price" in changes:
        db_changes["discount_price_paise"] = discount_paise
    if "image_url" in changes:
        db_changes["image_url"] = (changes["image_url"] or "").strip() or None
    if "stock_quantity" in changes and changes["stock_quantity"] is not None:
        db_changes["stock_quantity"] = changes["stock_quantity"]
    if "unit" in changes and changes["unit"] is not None:
        db_changes["unit"] = changes["unit"].value
    if "is_available" in changes and changes["is_available"] is not None:
        db_changes["is_available"] = int(changes["is_available"])

    row = products_repo.update(client, product_id, db_changes)
    if row is None:
        raise ProductNotFound(product_id)
    return to_out(row)


def delete_product(client: sqlite3.Connection, product_id: str) -> None:
    if not products_repo.delete(client, product_id):
        raise ProductNotFound(product_id)
