"""Place checkouts and wait until every order is paid. Standard library only.

Usage: python3 scripts/check_orders_paid.py --base-url http://localhost:8080 --count 20 --timeout-s 30
Prints PASS and exits 0 when all orders are paid in time; otherwise lists the others and exits 1.
"""

from __future__ import annotations  # macOS ships python3 3.9

import argparse
import json
import sys
import time
import urllib.request


def call(method: str, url: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="http://localhost:8080")
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--timeout-s", type=float, default=30)
    args = p.parse_args()

    start = time.monotonic()
    ids = []
    for i in range(args.count):
        body = {"customer_id": "layer1-check", "items": [{"product_id": 1 + i % 200, "quantity": 1}]}
        ids.append(call("POST", f"{args.base_url}/checkout", body)["order_id"])

    status: dict[str, str] = {}
    while time.monotonic() - start < args.timeout_s:
        status = {i: call("GET", f"{args.base_url}/orders/{i}")["status"] for i in ids}
        if all(s == "paid" for s in status.values()):
            print(f"PASS: {len(ids)}/{len(ids)} paid in {time.monotonic() - start:.1f}s")
            return 0
        time.sleep(0.5)

    not_paid = {i: s for i, s in status.items() if s != "paid"}
    print(f"FAIL: {len(ids) - len(not_paid)}/{len(ids)} paid after {args.timeout_s:.0f}s; not paid:")
    for order_id, s in not_paid.items():
        print(f"  {order_id} {s}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
