from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from oncall_contracts.openapi import validate_request, validate_response
from provider.app import app


@pytest.fixture
def client():
    return TestClient(app)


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
