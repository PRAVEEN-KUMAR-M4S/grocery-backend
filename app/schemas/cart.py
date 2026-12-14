from datetime import datetime

from pydantic import BaseModel, Field

# The database CHECK also enforces this limit.
MAX_ITEM_QUANTITY = 99


class CartItemAdd(BaseModel):
    product_id: str = Field(min_length=1, max_length=64)
    quantity: int = Field(default=1, ge=1, le=MAX_ITEM_QUANTITY)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=MAX_ITEM_QUANTITY)


class CartItemOut(BaseModel):
    product_id: str
    name: str
    image_url: str | None = None
    unit: str
    quantity: int
    unit_price: float
    line_total: float
    stock_quantity: int
    is_in_stock: bool


class CartOut(BaseModel):
    id: str
    items: list[CartItemOut]
    item_count: int
    total_quantity: int
    subtotal: float
    updated_at: datetime
