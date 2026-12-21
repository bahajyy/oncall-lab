"""Fake external payment provider. It approves every valid charge.

A request with an `Idempotency-Key` header is charged once: repeating it returns the first answer.
"""

from collections import OrderedDict
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field


class ChargeRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    order_id: UUID
    amount_cents: int = Field(ge=1)
    currency: Literal["EUR"]


def create_app(max_keys: int = 20_000) -> FastAPI:
    # shortcut: keys live in memory, so a restart forgets them. Enough for a fake provider;
    # a real one stores them. The limit keeps memory flat (over an hour of keys at 5 orders/s).
    charges: OrderedDict[str, tuple[ChargeRequest, dict]] = OrderedDict()

    app = FastAPI(title="provider")

    # async with no await inside: two requests with the same key cannot interleave.
    @app.post("/v1/charges")
    async def charge(
        req: ChargeRequest,
        idempotency_key: Annotated[str | None, Header(min_length=1, max_length=255)] = None,
    ) -> dict:
        if idempotency_key in charges:
            first_req, answer = charges[idempotency_key]
            if first_req != req:
                raise HTTPException(422, "idempotency key already used for a different charge")
            return answer
        answer = {"id": f"ch_{uuid4().hex}", "status": "approved"}
        if idempotency_key is not None:
            charges[idempotency_key] = (req, answer)
            if len(charges) > max_keys:
                charges.popitem(last=False)
        return answer

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
