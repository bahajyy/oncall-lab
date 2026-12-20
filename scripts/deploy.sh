#!/usr/bin/env bash
# The one way the shop reaches the cluster. Usage: TAG=<image tag> scripts/deploy.sh "<change cause>"
# Normally called by `make deploy MSG="..."`, which builds and imports the images first.
set -euo pipefail

cause="${1:?usage: TAG=<tag> scripts/deploy.sh \"<change cause>\"}"
tag="${TAG:?TAG must name the image tag to deploy}"
ns=shop
root="$(cd "$(dirname "$0")/.." && pwd)"
build="$root/platform/k8s/overlays/.build"

[ "$(kubectl config current-context)" = "k3d-oncall-lab" ] || { echo "FAIL: kubectl context is not k3d-oncall-lab" >&2; exit 1; }

# The overlay is one file; the build copy is overwritten on every deploy (git-ignored).
mkdir -p "$build"
# Quoted: an all-digit commit hash would otherwise be read as a number.
sed "s/newTag: dev/newTag: \"$tag\"/" "$root/platform/k8s/overlays/local/kustomization.yaml" > "$build/kustomization.yaml"

# A Job's pod template cannot change in place, so the migration Job is replaced on every deploy.
kubectl -n "$ns" delete job orders-migrate --ignore-not-found --wait=true >/dev/null 2>&1 || true
kubectl apply -k "$build"
kubectl -n "$ns" wait --for=condition=complete job/orders-migrate --timeout=300s

kubectl -n "$ns" annotate deployment --all kubernetes.io/change-cause="$cause" --overwrite >/dev/null
kubectl -n "$ns" rollout status statefulset/postgres --timeout=300s
for d in $(kubectl -n "$ns" get deployment -o name); do
  kubectl -n "$ns" rollout status "$d" --timeout=300s
done
echo "deployed $tag: $cause"
