# Phase 1 concepts

## Overview

Phase 1 builds a small online shop on a local Kubernetes cluster (k3d), injects realistic failures into it, and measures how well an AI on-call agent finds their causes. The target host is an Apple Silicon machine with 16 GB of memory.

- **Services:** api, orders and worker in Python FastAPI, and payments in Java Spring Boot.
- **Data:** Postgres, Redis, RabbitMQ and a fake external payment provider.
- **Load:** k6 sends a steady flow of synthetic customers.
- **Monitoring:** OpenTelemetry sends metrics to Prometheus, logs to Loki and traces to Tempo, viewed in Grafana.

How a run works:

1. A chaos tool injects one of seven failures. The seventh is a cascade: the Redis cache empties, every request goes to Postgres, and database connections run out.
2. An alert fires and starts a read-only AI agent built on the Claude API.
3. The agent investigates with tools for metrics, logs, traces and Kubernetes, and submits a structured incident report.
4. A scorer compares the report with a hidden answer key and records correctness, time to answer and cost.

That score is the baseline for later phases: an LLM gateway, a sandbox for the agent's tools, and an agent-proposed fix released with a canary deploy and rolled back if it fails.

## Scoring integrity

**The answer key must not leak to the agent.** The agent reads the same cluster the chaos tool changes, so a pod named `chaos-db-hog`, an environment variable such as `CHAOS_MODE=leak`, a scale-to-0 event or a log line saying "injecting slow query" would give the answer away. Therefore:

- Answer keys live outside the cluster and outside git (`~/.oncall-eval`).
- Failures are injected through realistic, unlabeled mechanisms: one neutral fault-flag channel per service, Toxiproxy, and real index or config changes. The bad config release is the exception: its deployment trail is the evidence.
- The agent has its own read-only Kubernetes account limited to the shop namespace.
- Each run's tool outputs are searched for failure names; a match marks the run invalid.

**Alerts describe symptoms, not causes.** An alert called `PostgresConnectionsExhausted` already names the service and the cause. Alerts are measured at the api entry point: checkout error rate, checkout p95 latency, order completion rate, order processing delay, and one saturation or restart alert. Cause-level metrics stay as data the agent has to query.

**Reports are structured.** The agent ends by calling a `submit_report` tool with a versioned JSON schema:

| Field | Content |
|---|---|
| `service` | One of: api, orders, worker, payments, postgres, redis, queue, payment-provider |
| `cause_category` | One of the seven failure ids, or `other` |
| `confidence` | How sure the agent is |
| `evidence` | Each item: tool, query, time range, excerpt |
| `suggested_fix` | Free text |
| `stop_reason` | `done`, `budget_exceeded` or `error` |
| `usage` | Tokens and cost |

- A run is correct only if `service` and `cause_category` both match. The answer key may list acceptable alternate services.
- The fix is recorded but not scored in phase 1.
- Later phases may add optional fields, never rename or remove them.

**A baseline needs repeated runs.** Model answers vary, so each failure runs 5 times (35 runs in total), the same number in every phase. Reports include pass rate, median and worst case. Time runs from alert to report; cost is tokens multiplied by a versioned price table. Each baseline records every version involved: model, prompt, tools, app, chaos, alert rules and scorer.

| Phase | Must improve | Must not get worse |
|---|---|---|
| Gateway | Cost | Correctness |
| Sandbox | Prompt injection test passes | Correctness |
| Fix and canary | New metric: did the fix work | Correctness |

## Failures

Each failure is a self-contained unit with six parts: inject, a check that it is active, the alert it should fire, a timeout, an undo that is safe to run twice, and a recovery check.

| Failure | Design notes |
|---|---|
| 1. Database connections run out | The application pool, not the Postgres server limit. The pool exposes metrics. |
| 2. Slow query | Drops an index on a table seeded with hundreds of thousands of rows; `pg_stat_statements` is on. |
| 3. Queue backlog | The worker is slowed through its fault flag, not scaled to 0. Alerted on processing delay. |
| 4. Payment provider timeout | Toxiproxy in front of the fake provider; payments has explicit timeouts. |
| 5. Memory leak in payments | JVM flags make it end in a predictable crash and restart. Leak speed is adjustable. |
| 6. Bad config release | Passes health checks but breaks behaviour (for example a 1 ms timeout), released through the normal deploy path. |
| 7. Cache cascade | Redis empties, load moves to Postgres, connections run out. The correct answer is the first cause, not the loudest symptom. |

In failures 1 to 6, Redis is a healthy component the agent must rule out from its hit and miss metrics.

The agent needs pod status, metric name discovery and rollout history tools; without them some failures cannot be diagnosed and the score would measure missing tools rather than the agent.

## Episode runner

One run at a time, in this order: health check, inject, wait for the alert, agent, report, undo, recovery check, score.

- State is saved before injecting; `chaos reset` restores it, including after a crash.
- The run id goes to the scorer, never to the agent.
- If no alert fires, the run is invalid rather than an agent failure.
- Every agent query is limited to the run's time window.
- The alert receiver removes duplicates, ignores "resolved" notices and starts one investigation per incident.

## Limits

- **Agent budget:** caps on turns, tokens per call and cost per run. Hitting a cap ends the run as `budget_exceeded`, scored incorrect. Tools truncate output and say so. Prompt caching covers the system prompt and tool definitions. The model version is pinned.
- **Memory:** the cluster needs roughly 4 to 6.5 GB. Every pod has a memory limit, monitoring pods have priority, retention is short, and k6, the agent and the scorer run outside the cluster.
- **Missing data:** tools return "data unavailable" rather than an empty result.

## Extension points

- **Model client:** the only code that calls the model; its address is configuration, so the phase 2 gateway is a configuration change.
- **Tool dispatcher:** every tool call goes through one dispatcher that logs it. The sandbox replaces it in phase 3. Tool output is treated as untrusted data from the start.
- **One deployment path:** every change, including the bad config release, goes through the same versioned path. Phase 4 adds canary and rollback to it.
- **Shared contracts:** alert, report, answer key, score and usage formats live in one dependency-free package. HTTP interfaces are OpenAPI files.
- **Monitoring conventions:** one OpenTelemetry Collector, consistent service names, JSON logs with trace ids, the OpenTelemetry Java agent for payments, one server process per Python pod, fixed-rate load.
- **Fault flags:** the same off-by-default mechanism in every service, kept out of business logic.
- **Agent telemetry:** every investigation is a trace with one span per model and tool call; the agent's own telemetry is filtered out of its queries. Recorded tool responses allow replay without the cluster.

## Reducing bias

The same project designs the failures and the prompt, so results can drift towards those seven causes. Mitigations:

- The prompt never lists the failure types.
- One or two failures are held back as a test set the prompt was never tuned on.
- A "no failure" run, where the agent should report that it found nothing.
- Adjustable background noise.

## Goals and non-goals

**Goals**
- The shop on k3d with metrics, logs and traces and symptom-only alerts.
- Seven failures with inject, check, undo and recovery steps and hidden answer keys.
- An episode runner, a read-only agent with a budget cap, a structured report and an exact-match scorer over repeated runs.

**Non-goals**
- The LLM gateway, the sandbox, automatic fixes and canary deploys (later phases).
- Scoring the suggested fix.
- Using a model to judge reports.

## Alternatives considered

- **OpenTelemetry Demo as the target app:** a custom shop gives full control over code paths, telemetry and failure points.
- **All-Python services without Redis:** a JVM service and a cache add failure modes a single runtime lacks.
- **Docker Compose instead of k3d:** the agent needs Kubernetes events and rollout history.
- **A model as the scoring judge:** adds cost and noise to the baseline; exact-match fields are used instead.
- **Redis Streams instead of RabbitMQ:** cache and queue would fail together; RabbitMQ has built-in metrics and end-to-end traces.
