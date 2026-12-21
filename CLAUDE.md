# CLAUDE.md

Guidance for AI coding agents in this repo. Read [README.md](README.md) first for what the system is. The design is in [docs/designs/](docs/designs) and every past choice is in [docs/decisions.md](docs/decisions.md).

## Where things live

```text
contracts/openapi/*.yaml               HTTP contracts; contracts/src/oncall_contracts/ for the queue message
shop/<svc>/src/<svc>/app.py            FastAPI app for api, orders, provider; worker/main.py for the worker
shop/<svc>/src/<svc>/config.py         settings (pydantic-settings, env prefix per service, e.g. ORDERS_, WORKER_)
shop/orders/src/orders/migrations/     Alembic migrations, run by the orders-migrate Job
shop/payments/src/main/java/lab/oncall/payments/   Spring Boot service; config in src/main/resources/application.yaml
platform/k8s/base/                     one folder of manifests per component
platform/k8s/overlays/local/           image tags, ConfigMaps and Secrets (configMapGenerator, secretGenerator)
scripts/deploy.sh                      what make deploy runs
```

## Evaluation data

Never read or write `~/.oncall-eval`: it holds answer keys and run results, and the agent under test must never see them. Answer keys and evaluation results are never committed.

## Git

- Commits and pull requests carry no AI attribution: no `Co-Authored-By` trailer, no "Generated with" line, no AI git identity. Use the repository's configured git identity.
- Work on `dev` or a branch cut from it. `main` only receives merges.
- Commit messages are short and imperative, describing what changed (for example "Add worker that charges payments and settles orders").

## Working style

- Test first: write the failing test, watch it fail for the right reason, make it pass, then run the whole suite (`make test`).
- Plan in ordered steps with a "done when" check. Never plan in days or weeks.
- No emojis in code, docs or messages.
- Prefer the smallest change that fully solves the task. Mark a known limit in code with `shortcut: <limit>, <when to upgrade>`.

## Environment (Apple Silicon)

New shells may not have the tools on PATH. Start each command with:

```bash
eval "$(/opt/homebrew/bin/brew shellenv)"
export JAVA_HOME=/opt/homebrew/opt/openjdk@21 PATH="/opt/homebrew/opt/openjdk@21/bin:$PATH"
```

- **Homebrew:** use the native one in `/opt/homebrew`, not an Intel Homebrew in `/usr/local`.
- **Colima:** must be running (`colima status`) for Docker, k3d and testcontainers.
- **Running pytest outside `make`:** also export `DOCKER_HOST=unix://$HOME/.colima/default/docker.sock TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE=/var/run/docker.sock`. The Makefile already does this.
- **Cluster:** the kubectl context must be `k3d-oncall-lab`. The shop is in namespace `shop` and answers on `http://localhost:8080`.

## Commands

```bash
make test                      # all Python and Java tests
uv run pytest shop/orders -q   # one service
cd shop/payments && ./gradlew test   # Java only
uv run ruff format shop contracts && uv run ruff check shop contracts
make deploy MSG="why"          # the only way to change the cluster
make check-1                   # tests + steady load + 20 orders reach paid
```

`make test` needs only Colima. `make check-1` also needs a deployed cluster (`make deploy` first).

## Rules the code depends on

- **Contracts first.** Every HTTP interface lives in `contracts/openapi/*.yaml`. Change the contract, then the service, then its callers. The tests check both sides against the YAML. The queue message is `oncall_contracts.messages.OrderCreated`.
- **Data ownership.** Only `orders` touches Postgres and Redis. `api`, `worker` and `payments` keep no state; `provider` keeps recent idempotency keys in memory.
- **Money.** Amounts are integer cents (`*_cents`), and the currency is always `"EUR"`.
- **Messages.** `orders` never publishes directly: `repository.create_order` writes the message to the `outbox` table in the order's transaction, and `OutboxRelay` sends it. Delivery is at least once, so every consumer must be safe to repeat.
- **Charges.** The order id is the provider's `Idempotency-Key`. Never charge without it.
- **Failed messages.** `worker/retries.py` copies a message to a retry queue or to `order.created.dead`, then acks the original, in that order. RabbitMQ refuses to redeclare a queue with other arguments, so the delay is part of the retry queue's name.
- **Order states.** `pending` moves to `paid` or `failed`, once. Repeating the same status is a no-op returning 200; a different final status returns 409. Redelivery safety depends on this.
- **Readiness.** `/readyz` must never call anything a failure could slow down: the database pool, Redis, or another service. Otherwise failures 1, 2 and 7 would show up as pods leaving the Service instead of slow checkouts. A service must not crash when RabbitMQ is not up yet: `worker` retries and reports not ready, and `orders` keeps accepting orders. `orders` becomes ready once it has seen the newest table, so a new pod waits for the migration Job.
- **Rollouts.** Every pod that serves traffic has a 5 s `preStop` pause. Keep it on new services, or releases drop requests.
- **One process per Python pod.** No `--workers`. Each service starts with `python -m <service>`, from the shared `shop/python.Dockerfile`.
- **One deploy path.** Only `make deploy MSG="..."`. Do not `kubectl apply` by hand; failure 6 is a bad release that must go through this same path and show in rollout history.
- **payments settings.** `PAYMENTS_PROVIDER_*` env vars are mapped explicitly in `application.yaml`, because Spring's relaxed binding would ignore those names. The provider client stays on HTTP/1.1: Java's default HTTP/2 upgrade makes uvicorn drop the request body.
- **Fault flags (layer 3).** Off by default, on a separate admin port, with names that describe behaviour, not the failure. Flag state never appears in logs or metrics.

## Known traps

- **uv keeps a stale, empty build** of a workspace package created before its `src/` existed. Fix with `uv sync --reinstall-package <name>`.
- **Python tests use `--import-mode=importlib`.** A tests folder that imports shared helpers needs an `__init__.py` (see `shop/worker/tests/`).
- **Spring Boot 4 splits starters:** `spring-boot-starter-restclient` for `RestClient.Builder`, and `spring-boot-starter-webmvc-test` for `@WebMvcTest` (package `org.springframework.boot.webmvc.test.autoconfigure`).
- **macOS `python3` is 3.9.** Scripts in `scripts/` that run with plain `python3` need `from __future__ import annotations` and the standard library only.
- **Image tags are commit hashes,** and some are all digits, so they must be quoted in YAML. `deploy.sh` does this.
- **Exec probes run as root.** Do not use `rabbitmq-diagnostics` as a probe: it can create the Erlang cookie before the server does and crash it. Use a TCP check.

## Skills in this repo

`.claude/skills/` holds task guides: `deploy-shop`, `change-contract`, `add-migration` and `debug-shop`. Use them for those tasks.
