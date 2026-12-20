from typing import Literal
from uuid import UUID

import httpx

from worker.config import Settings


class PaymentsUnavailable(Exception):
    pass


class PaymentsClient:
    def __init__(self, settings: Settings):
        self._http = httpx.AsyncClient(base_url=settings.payments_url, timeout=settings.http_timeout_s)

    async def charge(self, order_id: UUID, amount_cents: int) -> Literal["approved", "declined"]:
        body = {"order_id": str(order_id), "amount_cents": amount_cents, "currency": "EUR"}
        try:
            r = await self._http.post("/charges", json=body)
        except httpx.TransportError as e:
            raise PaymentsUnavailable(repr(e)) from e
        if r.status_code >= 500:
            raise PaymentsUnavailable(f"payments answered {r.status_code}")
        r.raise_for_status()
        return r.json()["status"]

    async def aclose(self) -> None:
        await self._http.aclose()


class OrdersClient:
    def __init__(self, settings: Settings):
        self._http = httpx.AsyncClient(base_url=settings.orders_url, timeout=settings.http_timeout_s)

    async def set_status(self, order_id: UUID, status: Literal["paid", "failed"]) -> None:
        """Done on 200, and on 409 (the order already has a different final status). Raises otherwise."""
        r = await self._http.patch(f"/orders/{order_id}", json={"status": status})
        if r.status_code == 409:
            return
        r.raise_for_status()

    async def aclose(self) -> None:
        await self._http.aclose()
