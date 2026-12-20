"""Customer entry point. Checks requests, then forwards them to orders."""

import logging
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.config import Settings

log = logging.getLogger("api")
PASS_THROUGH = {200, 201, 404, 422}


class OrderLine(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=10)


class Checkout(BaseModel):
    """Same rules as NewOrder in contracts/openapi/api.yaml."""

    customer_id: str = Field(min_length=1, max_length=64)
    items: list[OrderLine] = Field(min_length=1, max_length=20)


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(base_url=settings.orders_url, timeout=settings.http_timeout_s) as http:
            app.state.orders = http
            yield

    app = FastAPI(title="api", lifespan=lifespan)

    async def forward(method: str, path: str, body: dict | None = None) -> JSONResponse:
        try:
            r = await app.state.orders.request(method, path, json=body)
        except httpx.HTTPError as e:
            log.warning("orders call failed: %s %s %r", method, path, e)
            return JSONResponse({"detail": "orders unavailable"}, status_code=503)
        if r.status_code not in PASS_THROUGH:
            log.warning("orders answered %s for %s %s", r.status_code, method, path)
            return JSONResponse({"detail": "orders unavailable"}, status_code=503)
        return JSONResponse(r.json(), status_code=r.status_code)

    @app.get("/products")
    async def products():
        return await forward("GET", "/products")

    @app.post("/checkout")
    async def checkout(body: Checkout):
        return await forward("POST", "/orders", body.model_dump())

    @app.get("/orders/{order_id}")
    async def get_order(order_id: UUID):
        return await forward("GET", f"/orders/{order_id}")

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        try:
            ok = (await app.state.orders.get("/readyz")).status_code == 200
        except httpx.HTTPError:
            ok = False
        if not ok:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        return {"status": "ok"}

    return app


def main_app() -> FastAPI:
    return create_app(Settings())
