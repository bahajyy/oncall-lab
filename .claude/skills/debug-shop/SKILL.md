---
name: debug-shop
description: Find out why the oncall-lab shop misbehaves on the k3d cluster: orders stuck in pending or ending failed, 503s from checkout, pods restarting or not ready, slow checkouts, a growing queue, or a failing make check-1. Use this whenever something in the running shop is wrong, before changing any code.
---

# Debug the running shop

Work from the symptom inward, and find the cause before changing code. Write a failing test that reproduces the cause, then fix it. Two real bugs found this way:
- payments' Java HTTP client sent an HTTP/2 upgrade header, and uvicorn dropped the request body.
- An exec probe crashed RabbitMQ on its first start.

Start each shell with `eval "$(/opt/homebrew/bin/brew shellenv)"`. Everything runs in namespace `shop`.

## First look

```bash
kubectl -n shop get pods                                   # READY, STATUS, RESTARTS
kubectl -n shop get events --sort-by=.lastTimestamp | tail -20
kubectl -n shop rollout history deploy/<name>              # was there a recent release? why?
```

## By symptom

| Symptom | Where to look |
| --- | --- |
| Order ends `failed` | `kubectl -n shop logs deploy/worker --tail=50`: "payment unavailable: ..." names the reason. Then `kubectl -n shop logs deploy/payments \| grep -E "WARN\|ERROR"`. |
| Order stays `pending` | Queue depth: `kubectl -n shop exec deploy/rabbitmq -- rabbitmqctl list_queues -q name messages messages_unacknowledged`. In a `.retry.` queue: it failed and waits; the worker logs "message moved to ...". In `order.created.dead`: out of retries or unreadable, and the `x-error` header says why; fix the cause, then `make redrive`. In no queue: is it still in the `outbox` table? `orders` logs "outbox not sent" when RabbitMQ refuses it. |
| Checkout 503 "orders unavailable" | orders is down, slow or answering 5xx: `kubectl -n shop logs deploy/orders --tail=50`. |
| Checkout slow | Database pool or queries. Activity: `kubectl -n shop exec postgres-0 -- psql -U shop -d shop -c "select state, count(*) from pg_stat_activity group by 1"`. Does `ix_orders_customer_created` exist (`\di`)? |
| Every charge times out after `provider` was replaced | Toxiproxy is stuck connecting to the old address and accepts nobody until that attempt gives up (over a minute). Its log stops at "Accepted client". |
| Provider path | Toxiproxy: `kubectl -n shop exec deploy/toxiproxy -- /toxiproxy-cli list` and `... /toxiproxy-cli inspect provider` (any toxics left over?). |
| Pod restarts | `kubectl -n shop get pod <pod> -o jsonpath='{.status.containerStatuses[0].lastState}'` and `kubectl -n shop logs <pod> --previous`. `OOMKilled` or exit code 3 from the JVM means memory. |
| Pod not ready | `/readyz` must not depend on the database, Redis or other services. If it does, that is the bug (see CLAUDE.md, "Readiness"). |

## Useful one-liners

```bash
# order counts by status
kubectl -n shop exec postgres-0 -- psql -U shop -d shop -tAc "select status, count(*) from orders group by 1"
# one order end to end
ID=$(curl -s -XPOST localhost:8080/checkout -H 'content-type: application/json' \
  -d '{"customer_id":"debug","items":[{"product_id":1,"quantity":1}]}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["order_id"])')
sleep 1; curl -s localhost:8080/orders/$ID
# live logs of every service
kubectl -n shop logs -f -l app.kubernetes.io/part-of=oncall-lab --max-log-requests 10 --prefix
```

## Do not

- Do not use `~/.oncall-eval` or the answer keys to "debug" a planned failure. That is the agent's job, and reading them spoils the evaluation.
- Do not fix things in the cluster by hand (`kubectl edit`, `exec` into a container and change files). Fix the code or manifests and use `make deploy`.
