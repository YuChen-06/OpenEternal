#!/bin/bash
# OpenEternal Semgrep SAST Scanner
# Usage: ./scripts/run_semgrep.sh [--ci]
#
# Runs semgrep with the project's .semgrep.yml ruleset.
# Exit code 0 = no findings, 1 = findings detected, 2 = semgrep error.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG="$REPO_ROOT/.semgrep.yml"

if ! command -v semgrep &>/dev/null; then
  echo "[error] semgrep not found on PATH. Install with: pip install semgrep" >&2
  exit 2
fi

if [ ! -f "$CONFIG" ]; then
  echo "[error] $CONFIG not found" >&2
  exit 2
fi

EXTRA_FLAGS=("--config" "$CONFIG")

# In CI mode, output SARIF for GitHub Code Scanning integration
if [ "${1:-}" = "--ci" ]; then
  EXTRA_FLAGS+=("--sarif" "--output" "$REPO_ROOT/semgrep-results.sarif")
  echo "SARIF output: $REPO_ROOT/semgrep-results.sarif"
fi

echo "=== semgrep SAST scan ==="
cd "$REPO_ROOT"

# Scan src/ and scripts/ only; skip tests, web/, and archive
semgrep scan \
  "${EXTRA_FLAGS[@]}" \
  --severity ERROR \
  --severity WARNING \
  --exclude="tests/**" \
  --exclude="web/**" \
  --exclude="scripts/archive/**" \
  --exclude="__pycache__" \
  src/ scripts/ \
  && echo "=== semgrep: clean ===" \
  || { echo "=== semgrep: findings detected ==="; exit 1; }
