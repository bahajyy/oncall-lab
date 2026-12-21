# oncall-lab

An evaluation environment for AI on-call agents. A small online shop runs on a local Kubernetes cluster under steady load. A chaos tool breaks it in realistic ways, and an AI on-call agent investigates each alert from metrics, logs and traces. A scorer compares the agent's report with a hidden answer key.

## Architecture

```mermaid
flowchart LR
  k6([k6 load]) -->|POST /checkout| api
  subgraph cluster [k3d cluster, namespace shop]
    api -->|POST /orders| orders
    orders -->|product cache| redis[(Redis)]
    orders -->|orders, products| pg[(Postgres)]
    orders -->|publish order.created| mq[(RabbitMQ)]
    mq -->|deliver| worker
    worker -->|POST /charges| payments
    payments --> toxi[Toxiproxy]
    toxi --> provider
    worker -->|PATCH status| orders
  end
```

A checkout is saved as `pending` and answered at once. In the background, the worker charges the card through payments and marks the order `paid` or `failed`.

- **No lost orders:** the order and its message are saved in one transaction (outbox pattern), so checkout keeps working while RabbitMQ is down.
- **No double charges:** each charge carries an idempotency key, so a repeated message charges the card once.
- **No endless retries:** a failed message is retried with growing delays, then moved to a dead-letter queue.

| Service | Stack | Job |
| --- | --- | --- |
| `api` | Python FastAPI | Entry point. Checks input and forwards to orders. |
| `orders` | Python FastAPI, SQLAlchemy | Owns products and orders. The only service that uses Postgres and Redis. |
| `worker` | Python, aio-pika | Takes `order.created` from RabbitMQ, charges, records the result. |
| `payments` | Java 21, Spring Boot 4 | Calls the card provider with fixed timeouts. |
| `provider` | Python FastAPI | Fake card company, behind Toxiproxy so faults can be injected. |

Every HTTP interface is defined in [`contracts/openapi/`](contracts/openapi), and each service and caller is tested against it.

## Quick start

Requires an Apple Silicon Mac with Homebrew.

```bash
brew install colima docker k3d kubectl helm uv openjdk@21 k6
make runtime-up
make cluster-up
make deploy MSG="first deploy"
```

The shop answers on `http://localhost:8080`: `GET /products`, `POST /checkout`, `GET /orders/{id}`.

| Command | What it does |
| --- | --- |
| `make test` | All Python and Java tests |
| `make deploy MSG="..."` | Build, import and roll out every service; `MSG` is the release reason |
| `make load` | Steady k6 load against the shop |
| `make redrive` | Send dead-lettered messages back to the main queue |

## Repository layout

```text
contracts/   OpenAPI files and the queue message
shop/        api, orders, worker, provider (Python) and payments (Java)
platform/    k3d cluster and Kubernetes manifests
scripts/     deploy and checks
loadgen/     k6 load
docs/        design and decisions
```

## Docs

- [Concepts](docs/designs/phase-1-concepts.md)
- [Architecture](docs/designs/phase-1-architecture.md)
- [Decisions](docs/decisions.md)
- [CLAUDE.md](CLAUDE.md): rules for AI coding agents
