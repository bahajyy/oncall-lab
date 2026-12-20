---
name: deploy-shop
description: Build, deploy and verify the oncall-lab shop on the local k3d cluster. Use this whenever a change to shop code, Kubernetes manifests or config must reach the cluster, when asked to deploy, release, roll out, redeploy or "try it on the cluster", or when running the layer done checks (make check-0, make check-1) after a deploy.
---

# Deploy the shop

There is one deploy path: `make deploy MSG="..."`. Planned failure 6 is a bad config release that must travel through this same path and show up in rollout history. Never use `kubectl apply`, `kubectl edit` or `kubectl set image` by hand.

## Before deploying

1. Load tools: `eval "$(/opt/homebrew/bin/brew shellenv)"`.
2. Check the runtime and the cluster. If either is not up, run `make runtime-up` or `make cluster-up`.
   ```bash
   colima status
   kubectl config current-context    # must print k3d-oncall-lab
   ```
3. Run `make test`. Do not deploy red code.
4. Prefer to commit first. With uncommitted changes the images are tagged `<hash>-dirty`, which makes the release harder to trace.

## Deploy

```bash
make deploy MSG="payments: raise read timeout to 3 s"
```

Write `MSG` as the reason for the release, as an on-call engineer reading the history would want it. It becomes the `kubernetes.io/change-cause` of every Deployment.

What the command does:
1. Builds 5 images tagged with the commit hash.
2. Imports them with `k3d image import` (there is no registry).
3. `scripts/deploy.sh` writes `platform/k8s/overlays/.build/` with the tag (git-ignored).
4. Replaces the `orders-migrate` Job and runs `kubectl apply -k`.
5. Waits for the migration, then for every rollout.

## Verify

```bash
kubectl -n shop get pods                              # all 1/1 Running, RESTARTS 0
curl -s localhost:8080/products | head -c 100
python3 scripts/check_orders_paid.py --count 5        # PASS: 5/5 paid
kubectl -n shop rollout history deploy/payments       # your MSG is the newest entry
make check-1                                          # full layer 1 check under load
```

A restart count above 0 after a deploy is a bug to investigate: it would set off the future `ServiceRestarting` alert. Use the debug-shop skill.

## If the deploy fails

| Symptom | Likely cause |
| --- | --- |
| `cannot unmarshal number into ... newTag` | The tag is not quoted in the overlay; `deploy.sh` must quote it |
| Job `orders-migrate` never completes | Postgres not ready, or a broken migration: `kubectl -n shop logs job/orders-migrate` |
| Rollout stuck, pod not ready | Read the pod's events: `kubectl -n shop describe pod <pod>` |
| `ErrImageNeverPull` / `ImagePullBackOff` on `oncall/*` | The image was not imported; rerun `make images` |
