from uuid import UUID

from worker.clients import PaymentsUnavailable


class FakePayments:
    def __init__(self, answer: str = "approved", unavailable: bool = False):
        self.answer = answer
        self.unavailable = unavailable
        self.calls: list[tuple[UUID, int]] = []

    async def charge(self, order_id: UUID, amount_cents: int) -> str:
        self.calls.append((order_id, amount_cents))
        if self.unavailable:
            raise PaymentsUnavailable("down")
        return self.answer


class FakeOrders:
    def __init__(self, failures_before_success: int = 0):
        self.failures_left = failures_before_success
        self.attempts = 0
        self.calls: list[tuple[UUID, str]] = []

    async def set_status(self, order_id: UUID, status: str) -> None:
        self.attempts += 1
        if self.failures_left > 0:
            self.failures_left -= 1
            raise RuntimeError("orders unavailable")
        self.calls.append((order_id, status))
