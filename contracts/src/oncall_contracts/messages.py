"""Messages sent over RabbitMQ."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ORDER_CREATED_QUEUE = "order.created"


class OrderCreated(BaseModel):
    order_id: UUID
    total_cents: int = Field(ge=1)
    currency: Literal["EUR"]
