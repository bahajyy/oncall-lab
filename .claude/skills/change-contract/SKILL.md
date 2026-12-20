---
name: change-contract
description: Add or change an HTTP endpoint, a request or response field, or the queue message between oncall-lab services. Use this whenever a change crosses a service boundary (api, orders, worker, payments, provider), touches contracts/openapi/*.yaml or oncall_contracts.messages, or someone says "add an endpoint", "add a field", "change the API" or "the services disagree".
---

# Change a contract between services

Every HTTP interface is defined once in `contracts/openapi/`. Each service checks its own answers against its file. Each caller checks its outgoing requests against the file of the service it calls. A change that skips a step fails tests, which is the point.

## Order of work

1. **Find both sides.** Use this map:

   | File | Served by | Called by |
   | --- | --- | --- |
   | `api.yaml` | `shop/api` | k6, `scripts/check_orders_paid.py` |
   | `orders.yaml` | `shop/orders` | `shop/api`, `shop/worker` |
   | `payments.yaml` | `shop/payments` (Java) | `shop/worker` |
   | `provider.yaml` | `shop/provider` | `shop/payments` (Java) |
   | `_shared.yaml` | `Product`, `Order`, `NewOrder` | used by `api.yaml` and `orders.yaml` |
   | `oncall_contracts/messages.py` | `OrderCreated`, published by orders | consumed by worker |

2. **Change the YAML first.** Use OpenAPI 3.1, `additionalProperties: false` on objects, money as an integer `*_cents` field with `minimum: 1`, and `currency` as enum `[EUR]`.

3. **Write failing tests on both sides.**
   - Python service: call the route through `httpx.ASGITransport` and check the answer with `validate_response("<file>", METHOD, path, status, body)`.
   - Python caller: mock the call with respx and check the outgoing body with `validate_request(...)`. Examples are in `shop/worker/tests/test_clients_contract.py` and `shop/api/tests/test_app.py`.
   - Java: `@WebMvcTest` with `.andExpect(openApi().isValid("payments.yaml"))`. The YAML files are on the test classpath through `build.gradle`.

4. **Change the code.** Pydantic models in Python and records in Java. Java JSON is snake_case through `spring.jackson.property-naming-strategy`.

5. **Run everything:** `make test`. A caller you forgot shows up as a failing contract test.

6. **Update the docs** if the change is visible to users: the README service table or endpoint list.

## Rules to keep

- Validate input at the edge (api) and again in the owning service (orders). Do not trust callers.
- A new field in a response is safe. Removing or renaming one breaks callers; change every caller in the same commit.
- A new status code a caller does not handle must be mapped on purpose. Today api turns everything except 200, 201, 404 and 422 into 503.
- Keep `/healthz` and `/readyz` in every service file except `payments.yaml`, which uses Spring's actuator.
