#!/bin/bash
# OpenEternal Verification Gates
# Usage: ./scripts/verify.sh [fast|changed|full|governance]

set -e

MODE=${1:-fast}
REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)

echo "=== verify:$MODE ==="

case "$MODE" in
  fast)
    echo "[1/2] Ruff lint..."
    cd "$REPO_ROOT" && uv run ruff check src/
    echo "[2/2] TypeScript check..."
    cd "$REPO_ROOT/web" && npx tsc -b --noEmit
    echo "=== verify:fast PASSED ==="
    ;;

  changed)
    CHANGED=$(cd "$REPO_ROOT" && git diff --name-only refs/remotes/origin/HEAD...HEAD 2>/dev/null || git diff --name-only HEAD~1)
    echo "Changed files: $(echo "$CHANGED" | wc -l)"

    # Backend changes
    if echo "$CHANGED" | grep -q "^src/"; then
      echo "[1/3] Backend tests (changed scope)..."
      cd "$REPO_ROOT" && uv run pytest tests/unit/ -q --timeout=30
    fi

    # Frontend changes
    if echo "$CHANGED" | grep -q "^web/"; then
      echo "[2/3] Frontend check..."
      cd "$REPO_ROOT/web" && npx tsc -b --noEmit && npx vitest run
    fi

    # Doc changes
    if echo "$CHANGED" | grep -q "^docs/sops/"; then
      echo "[3/3] SOP schema check..."
      cd "$REPO_ROOT" && uv run python scripts/check_sop_schema.py
    fi

    echo "=== verify:changed PASSED ==="
    ;;

  full)
    echo "[1/4] Backend tests..."
    cd "$REPO_ROOT" && uv run pytest -q
    echo "[2/4] Frontend check..."
    cd "$REPO_ROOT/web" && npx tsc -b --noEmit && npx vitest run
    echo "[3/4] Ruff lint..."
    cd "$REPO_ROOT" && uv run ruff check src/
    echo "[4/4] Governance scripts (--skip-tests)..."
    cd "$REPO_ROOT" && uv run python scripts/run_governance_checks.py --skip-tests
    echo "=== verify:full PASSED ==="
    ;;

  governance)
    echo "[1/5] All of verify:full..."
    "$0" full
    echo "[2/5] Mypy..."
    cd "$REPO_ROOT" && uv run mypy src/ \
      scripts/check_doc_sync.py scripts/check_plan_links.py \
      scripts/check_runtime_state_hygiene.py scripts/check_sop_schema.py \
      scripts/hooks/review_stop_scope.py scripts/run_governance_checks.py \
      scripts/check_wheel_contents.py scripts/smoke_release_artifact.py
    echo "[3/5] Frontend build..."
    cd "$REPO_ROOT/web" && npm run build
    echo "[4/5] Ruff (full)..."
    cd "$REPO_ROOT" && uv run ruff check .
    echo "[5/5] Governance scripts (--skip-tests)..."
    cd "$REPO_ROOT" && uv run python scripts/run_governance_checks.py --skip-tests
    echo "=== verify:governance PASSED ==="
    ;;

  *)
    echo "Usage: $0 [fast|changed|full|governance]"
    exit 1
    ;;
esac
