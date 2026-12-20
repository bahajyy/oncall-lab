"""Shapes that leave the service: HTTP bodies and cached values. They match contracts/openapi/orders.yaml."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Product(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    name: str
    price_cents: int


class OrderLine(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=10)


class NewOrder(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    items: list[OrderLine] = Field(min_length=1, max_length=20)


class StatusChange(BaseModel):
    status: Literal["paid", "failed"]


class OrderOut(BaseModel):
    order_id: UUID
    customer_id: str
    status: Literal["pending", "paid", "failed"]
    total_cents: int
    created_at: datetime
    paid_at: datetime | None
