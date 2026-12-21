# Phase 1 system architecture

How the phase 1 system is built. Changes to these choices are recorded in [decisions.md](../decisions.md).

## Overview

```text
                        HOST
  +-----------------------------------------------------------------+
  |  k6 load --------------------+                                  |
  |                              |                                  |
  |  episode runner -- chaos CLI |      answer keys and results     |
  |        |                     |      ~/.oncall-eval (not in git) |
  |        v                     |                                  |
  |  alert receiver --> agent --(read-only tools)--+                 |
  |        ^              |                        |                |
  |        |           Claude API                  |                |
  +--------|---------------------------------------|----------------+
           | webhook                               | queries
  +--------|---------------------------------------|----------------+
  |  k3d cluster                                   v                |
  |  namespace: monitoring                                          |
  |    Alertmanager <- Prometheus   Loki   Tempo   Grafana          |
  |                        ^          ^      ^                      |
  |                        +--- OpenTelemetry Collector ---+        |
  |                                                        ^        |
  |  namespace: shop                                       |        |
  |    api -> orders -> Postgres, Redis              (telemetry)    |
  |              |                                                  |
  |              v                                                  |
  |           RabbitMQ -> worker -> payments -> Toxiproxy -> provider|
  +-----------------------------------------------------------------+
```

## Shop services

| Service | Language | Job | Talks to |
| --- | --- | --- | --- |
| `api` | Python FastAPI | Entry point for customers: list products, check out, look up an order | `orders` |
| `orders` | Python FastAPI | Owns products and orders. The only service that uses Postgres and Redis. | Postgres, Redis, RabbitMQ |
| `worker` | Python | Takes new orders from the queue, charges payment, marks the order paid or failed, logs the notification | RabbitMQ, `payments`, `orders` |
| `payments` | Java Spring Boot | Charges a card through the external provider, with explicit timeouts | Toxiproxy, then `provider` |
| `provider` | Python FastAPI | Fake external payment provider | nothing |

**Checkout flow:**

1. k6 sends checkout to `api`.
2. `api` calls `orders`, which reads prices (Redis first, then Postgres), saves the order as `pending` together with its message (the outbox), and answers. A relay in `orders` then sends `order.created` to RabbitMQ.
3. `worker` takes the message and calls `payments`.
4. `payments` calls `provider` through Toxiproxy.
5. `worker` tells `orders` to mark the order `paid` or `failed`.

**When something goes wrong:**

- **RabbitMQ is down, or `orders` crashes:** the message stays in the outbox table and is sent later. Checkout keeps working.
- **A message arrives twice:** the order id is the provider's idempotency key, so the card is charged once, and repeating a status changes nothing.
- **Handling fails:** the message waits in a retry queue (1 s, 5 s, 30 s, 2 min, 10 min), then moves to `order.created.dead`. An unreadable message goes there at once. `make redrive` sends dead letters back.
- **The provider does not answer:** the order is marked `failed` at once, without a retry.

Known limits: RabbitMQ keeps its queues in a single pod without a volume, so replacing that pod loses the messages inside it. After a timeout the provider may have charged an order that is marked `failed`; there is no reconciliation.

**Data ownership:** only `orders` touches Postgres and Redis. `payments` and `worker` keep no state. `provider`, as an outside company, remembers recent idempotency keys. This keeps each failure tied to one owner.

## Monitoring

- **Telemetry path:** every service uses OpenTelemetry and sends to one OpenTelemetry Collector, which sends metrics to Prometheus, logs to Loki and traces to Tempo.
- **Charts:** kube-prometheus-stack (Prometheus, Alertmanager, Grafana, kube-state-metrics), plus Loki and Tempo as single-binary installs. This brings Alertmanager and restart metrics without extra work.
- **Exporters:** postgres_exporter (with `pg_stat_statements`), redis_exporter, and RabbitMQ's built-in Prometheus plugin.
- **Conventions:**
  - the same `service.name` everywhere
  - JSON logs with trace ids
  - the Java OpenTelemetry agent only, for payments
  - one server process per Python pod
- **Retention:** 24 hours for metrics, logs and traces. 
- **Priority:** monitoring pods get a higher PriorityClass, so they are not removed during an incident.

## Alerts (symptoms only)

| Alert | What users feel | Catches failures |
| --- | --- | --- |
| `CheckoutErrorRateHigh` | Checkouts fail | 1, 7 |
| `CheckoutLatencyHigh` | Checkouts are slow | 1, 2, 7 |
| `OrderCompletionLow` | Fewer orders get paid | 4, 5, 6 |
| `OrderProcessingDelayHigh` | Paid orders take too long | 3, 4 |
| `ServiceRestarting` | A part of the shop keeps restarting | 5 |

Thresholds and durations are defined in the monitoring layer. Steady load with no failure must fire none of them.

## The seven failures

| # | Failure id | How it is injected (no labels) | Answer key: service (also accepted) |
| --- | --- | --- | --- |
| 1 | `db-connections-exhausted` | Fault flag in `orders` holds connections from its own pool | orders (postgres) |
| 2 | `slow-query` | An index used by checkout is dropped on a table with hundreds of thousands of rows | postgres (orders) |
| 3 | `queue-backlog` | Fault flag in `worker` slows message handling | worker (queue) |
| 4 | `provider-timeout` | Toxiproxy adds latency to `provider` | payment-provider (payments) |
| 5 | `memory-leak` | Fault flag in `payments` keeps memory from every request, until the JVM crashes and restarts | payments |
| 6 | `bad-config-release` | A normal release sets the payment client timeout to 1 ms | payments |
| 7 | `cache-cascade` | Redis memory limit is lowered so the cache barely holds anything, so every request goes to Postgres and connections run out | redis (wrong: postgres) |

Inject, check, undo and recovery steps for each failure are defined in the failures layer.

**Fault flags:**

- Each service has the same off-by-default fault flag API on a separate admin port.
- Only the chaos tool on the host can reach it.
- Flag names describe behaviour, not failures.
- Flag state never appears in logs or metrics.

## Deployment

- **Shop:** kustomize base plus a local overlay, applied with `kubectl apply -k`. It's built into kubectl, and hash-named ConfigMaps make every config change a new rollout with history.
- **Third-party software:** Helm charts, with versions pinned in the repo.
- **Images:** built locally and loaded into k3d with `k3d image import`.
- **Release notes:** every release records a change-cause annotation.
- **One path:** a single `make deploy`. The bad config release (failure 6) goes through this same path.

## Agent side (runs on the host)

- **Alert receiver:** a small FastAPI app that Alertmanager calls through `host.k3d.internal`.
  - It removes duplicate alerts by group key and ignores "resolved" notices.
  - It hands one alert to the agent entry point.
  - `oncall investigate --alert <file>` runs the same entry point by hand.
- **Model client:** the only code that calls the Claude API. Its address comes from configuration, so the phase 2 gateway is a configuration change. It writes one usage record per call.
- **Tool dispatcher:** registers the tools, logs every call, shortens long outputs and limits queries to the run's time window. The phase 3 sandbox replaces it.
- **Tools (read-only):**
  - `query_metrics`
  - `list_metrics`
  - `search_logs`
  - `get_trace`
  - `search_traces`
  - `get_pod_status`
  - `get_events`
  - `get_rollout_history`
  - `submit_report`
- **Kubernetes access:** its own read-only service account, limited to the `shop` namespace.
- **Agent loop:** no agent framework.
- **Watching the agent:** each investigation is a trace in Tempo under `service.name=oncall-agent`. The tools filter that service out, so the agent doesn't investigate itself. The full transcript is saved with the result.
- **Replay mode:** recorded tool responses let the agent run again without the cluster.

## Evaluation

- **Episode runner:** health check, inject, wait for the alert, agent, report, undo, recovery check, score. One run at a time.
- **Answer keys and results:** stored in `~/.oncall-eval`, outside the repo and the cluster.
- **Results:** append-only JSON lines with a schema version.
- **Scorer:** exact match on service and cause. It reports pass rate, median and worst case per failure, plus time and cost.
- **Price table:** a versioned file in the repo.

## Contracts

The `contracts` package holds the shared formats:

- **Data models (Pydantic), exported as JSON Schema:** report, answer key, alert, usage record, score record
- **OpenAPI files:** for `api`, `orders`, `payments` and `provider`

Other packages depend on `contracts`. It depends on nothing.

## Repository layout

```text
oncall-lab/
  contracts/        shared schemas and OpenAPI files
  shop/
    api/  orders/  worker/  provider/   Python (uv)
    payments/                           Java 21, Spring Boot, Gradle
  platform/
    k3d/            cluster config
    k8s/            kustomize base and local overlay
    helm/           pinned values for third-party charts
    alerts/         alert rules
  chaos/            chaos CLI and failure definitions
  agent/            receiver, model client, dispatcher, tools, loop
  eval/             episode runner, scorer, price table
  loadgen/          k6 scripts
  scripts/          layer checks
  docs/             design notes and decisions
  Makefile
```

**Dependency rules:**

- `agent` never imports `chaos` or `eval`.
- `chaos` never imports `agent`.
- `eval` runs both only through their command lines.

## Tooling

| Tool | Use | Note |
| --- | --- | --- |
| Colima | Container runtime for Docker on macOS | Open source and command-line only. Docker Desktop or OrbStack also work. |
| k3d, kubectl, Helm | Cluster and deployment | |
| uv, Python 3.12 | Python services and tools | |
| JDK 21, Gradle | payments | |
| k6 | Load | |
| ruff, pytest, JUnit | Linting and tests | |

## Build layers

| Layer | Build | Done when (a script can check it) |
| --- | --- | --- |
| 0 | Tools, cluster, repo skeleton | `make check-0`: the cluster exists and all nodes are Ready |
| 1 | Shop services, Postgres, Redis, RabbitMQ, Toxiproxy, provider, k6 | Under steady k6 load, orders reach `paid` end to end, and the contract tests pass |
| 2 | Monitoring and alerts | One checkout shows up as a linked metric, log and trace, and a run of steady load fires no alert |
| 3 | Failures and chaos CLI | For each of the 7 failures: inject, check it's active, alert fires, undo, shop is healthy again |
| 4 | Agent, scorer, episode runner | A 35-run baseline table is produced |
