from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class Unit(str, Enum):
    kg = "kg"
    g = "g"
    litre = "litre"
    ml = "ml"
    piece = "piece"
    dozen = "dozen"
    bunch = "bunch"
    pack = "pack"


class ProductSort(str, Enum):
    newest = "newest"
    name = "name"
    price_asc = "price_asc"
    price_desc = "price_desc"


MAX_PRICE = Decimal("1000000")


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    category: str = Field(min_length=1, max_length=60)
    price: Decimal = Field(gt=0, le=MAX_PRICE)
    discount_price: Decimal | None = Field(default=None, gt=0, le=MAX_PRICE)
    image_url: str | None = Field(default=None, max_length=500)
    stock_quantity: int = Field(ge=0, le=1_000_000)
    unit: Unit
    is_available: bool = True

    @model_validator(mode="after")
    def discount_below_price(self):
        if self.discount_price is not None and self.discount_price >= self.price:
            raise ValueError("discount_price must be lower than price")
        return self


class ProductUpdate(BaseModel):
    """Every field optional: send only what changes.

    `discount_price: null` removes an existing discount.
    """

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    price: Decimal | None = Field(default=None, gt=0, le=MAX_PRICE)
    discount_price: Decimal | None = Field(default=None, gt=0, le=MAX_PRICE)
    image_url: str | None = Field(default=None, max_length=500)
    stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    unit: Unit | None = None
    is_available: bool | None = None


class ProductOut(BaseModel):
    id: str
    name: str
    description: str
    category: str
    price: float
    discount_price: float | None = None
    effective_price: float
    image_url: str | None = None
    stock_quantity: int
    unit: str
    is_available: bool
    is_in_stock: bool
    created_at: datetime
    updated_at: datetime


class ProductPage(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    page_size: int
    pages: int
