from pydantic import BaseModel, Field


class PaymentOrderOut(BaseModel):
    """What Flutter needs to open Razorpay Checkout.

    The key secret is not here and must never be here. Checkout uses the public
    key id plus the Razorpay order id.
    """

    order_id: str
    payment_id: str
    razorpay_key_id: str
    razorpay_order_id: str
    amount: float
    currency: str
    status: str


class PaymentVerifyIn(BaseModel):
    """The three values Razorpay Checkout returns to the app."""

    razorpay_order_id: str = Field(min_length=1, max_length=100)
    razorpay_payment_id: str = Field(min_length=1, max_length=100)
    razorpay_signature: str = Field(min_length=1, max_length=200)


class PaymentStatusOut(BaseModel):
    order_id: str
    payment_id: str
    razorpay_payment_id: str | None = None
    payment_status: str
    order_status: str
