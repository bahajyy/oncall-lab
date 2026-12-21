from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from oncall_contracts.openapi import validate_request, validate_response
from provider.app import create_app


@pytest.fixture
def client():
    return TestClient(create_app(max_keys=2))


def _charge(
    client, key: str, amount_cents: int = 500, order_id: str = "00000000-0000-0000-0000-000000000001"
):
    body = {"order_id": order_id, "amount_cents": amount_cents, "currency": "EUR"}
    return client.post("/v1/charges", json=body, headers={"Idempotency-Key": key})


def test_charge_is_approved_and_matches_contract(client):
    body = {"order_id": str(uuid4()), "amount_cents": 500, "currency": "EUR"}
    validate_request("provider", "POST", "/v1/charges", body)
    r = client.post("/v1/charges", json=body)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert r.json()["id"].startswith("ch_")
    validate_response("provider", "POST", "/v1/charges", 200, r.json())


def test_zero_amount_is_422(client):
    r = client.post("/v1/charges", json={"order_id": str(uuid4()), "amount_cents": 0, "currency": "EUR"})
    assert r.status_code == 422


def test_health_and_ready(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ok"}


def test_same_key_returns_the_first_charge(client):
    first, second = _charge(client, "k1"), _charge(client, "k1")
    assert second.status_code == 200
    assert second.json() == first.json()


def test_different_keys_are_different_charges(client):
    assert _charge(client, "k1").json()["id"] != _charge(client, "k2").json()["id"]


def test_same_key_with_another_amount_is_422(client):
    _charge(client, "k1", amount_cents=500)
    assert _charge(client, "k1", amount_cents=900).status_code == 422


def test_oldest_key_is_forgotten_when_the_store_is_full(client):
    first = _charge(client, "k1").json()
    kept = _charge(client, "k2").json()
    _charge(client, "k3")
    assert _charge(client, "k2").json() == kept
    assert _charge(client, "k1").json() != first


def test_without_a_key_every_call_is_a_new_charge(client):
    body = {"order_id": str(uuid4()), "amount_cents": 500, "currency": "EUR"}
    ids = {client.post("/v1/charges", json=body).json()["id"] for _ in range(2)}
    assert len(ids) == 2
