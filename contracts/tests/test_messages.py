from uuid import UUID

import pytest
from pydantic import ValidationError

from oncall_contracts.messages import OrderCreated


def test_order_created_round_trips():
    m = OrderCreated(order_id=UUID(int=1), total_cents=1999, currency="EUR")
    assert OrderCreated.model_validate_json(m.model_dump_json()) == m


def test_order_created_rejects_zero_total():
    with pytest.raises(ValidationError):
        OrderCreated(order_id=UUID(int=1), total_cents=0, currency="EUR")
