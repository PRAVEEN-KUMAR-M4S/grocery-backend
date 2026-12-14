from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class DeliveryIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(pattern=r"^[0-9+\- ]{10,15}$")
    address: str = Field(min_length=5, max_length=500)
    pincode: str = Field(pattern=r"^[0-9]{6}$")

    @field_validator("name", "phone", "address", "pincode", mode="before")
    @classmethod
    def trim(cls, value):
        """Remove outer spaces before the length and pattern checks run.

        Without this, a name of "   " passes min_length=1.
        """
        return value.strip() if isinstance(value, str) else value


class OrderCreate(BaseModel):
    delivery: DeliveryIn


class OrderItemOut(BaseModel):
    product_id: str | None = None
    name: str
    unit: str
    quantity: int
    unit_price: float
    line_total: float


class OrderOut(BaseModel):
    id: str
    status: str
    items: list[OrderItemOut]
    item_count: int
    total_quantity: int
    total: float
    delivery: DeliveryIn
    created_at: datetime
    updated_at: datetime


class OrderPage(BaseModel):
    items: list[OrderOut]
    total: int
    page: int
    page_size: int
    pages: int
