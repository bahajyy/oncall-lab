"""Fake external payment provider. It approves every valid charge."""

from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="provider")


class ChargeRequest(BaseModel):
    order_id: UUID
    amount_cents: int = Field(ge=1)
    currency: Literal["EUR"]


@app.post("/v1/charges")
def charge(req: ChargeRequest) -> dict:
    return {"id": f"ch_{uuid4().hex}", "status": "approved"}


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> dict:
    return {"status": "ok"}
