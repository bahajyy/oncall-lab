#!/usr/bin/env bash
# Layer 1 done check: all tests pass, and under steady k6 load every new order reaches `paid`
# and the k6 thresholds hold. Needs the shop deployed (`make deploy MSG=...`).
set -euo pipefail

base_url="${BASE_URL:-http://localhost:8080}"
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

make test

k6_log="$(mktemp -t oncall-k6)"
DURATION="${DURATION:-60s}" BASE_URL="$base_url" k6 run -q loadgen/steady.js > "$k6_log" 2>&1 &
k6_pid=$!
trap 'kill "$k6_pid" 2>/dev/null || true' EXIT

sleep 5  # let the load reach its steady rate before checking orders
if ! python3 scripts/check_orders_paid.py --base-url "$base_url" --count 20 --timeout-s 30; then
  echo "FAIL: layer 1 (orders did not reach paid under load)"
  exit 1
fi

if ! wait "$k6_pid"; then
  grep -E "✗|thresholds" "$k6_log" || tail -20 "$k6_log"
  echo "FAIL: layer 1 (k6 thresholds; full output in $k6_log)"
  exit 1
fi
trap - EXIT
echo "PASS: layer 1"
