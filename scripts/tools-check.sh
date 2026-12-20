#!/usr/bin/env bash
# Reports every missing tool instead of stopping at the first one.
set -u

missing=0
for tool in docker k3d kubectl helm uv java k6; do
  if command -v "$tool" >/dev/null 2>&1; then
    printf 'ok       %s\n' "$tool"
  else
    printf 'MISSING  %s\n' "$tool"
    missing=1
  fi
done

# macOS ships a /usr/bin/java stub that only prints an install hint.
if command -v java >/dev/null 2>&1 && ! java -version >/dev/null 2>&1; then
  echo 'MISSING  java (only the macOS stub is installed)'
  missing=1
fi

if ! docker info >/dev/null 2>&1; then
  echo 'NOT RUNNING  container runtime (start it with: colima start)'
  missing=1
fi

exit "$missing"
