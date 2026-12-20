#!/usr/bin/env bash
# Layer 0 is done when the cluster exists and every node is Ready.
set -euo pipefail

context="k3d-oncall-lab"

if ! kubectl config get-contexts -o name | grep -qx "$context"; then
  echo "FAIL: cluster context $context not found. Run: make cluster-up"
  exit 1
fi

nodes=$(kubectl --context "$context" get nodes --no-headers)
total=$(printf '%s\n' "$nodes" | grep -c .)
ready=$(printf '%s\n' "$nodes" | awk '$2 == "Ready"' | grep -c . || true)

if [ "$total" -eq 0 ] || [ "$ready" -ne "$total" ]; then
  echo "FAIL: $ready of $total nodes Ready"
  printf '%s\n' "$nodes"
  exit 1
fi

echo "PASS: layer 0 ($ready of $total nodes Ready)"
