import pytest

from oncall_contracts.openapi import ContractError, load_spec, validate_request, validate_response

ORDER_ID = "00000000-0000-0000-0000-000000000001"


def test_all_specs_load():
    for name in ["api", "orders", "payments", "provider"]:
        load_spec(name)


def test_valid_checkout_request_passes():
    validate_request(
        "api", "POST", "/checkout", {"customer_id": "c1", "items": [{"product_id": 1, "quantity": 2}]}
    )


def test_quantity_eleven_is_rejected():
    with pytest.raises(ContractError):
        validate_request(
            "api", "POST", "/checkout", {"customer_id": "c1", "items": [{"product_id": 1, "quantity": 11}]}
        )


def test_unknown_order_status_in_response_is_rejected():
    with pytest.raises(ContractError):
        validate_response(
            "orders",
            "GET",
            f"/orders/{ORDER_ID}",
            200,
            {
                "order_id": ORDER_ID,
                "customer_id": "c1",
                "status": "shipped",
                "total_cents": 100,
                "created_at": "2026-01-01T00:00:00Z",
                "paid_at": None,
            },
        )
