from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

# Keep the developer's personal .env out of the test process. Third-party
# imports (e.g. litellm) call load_dotenv() at import time, which would leak
# local vault paths and API keys into tests. Fixed width keeps Typer/Rich help
# output from wrapping differently per terminal. Typer forces terminal mode
# when GITHUB_ACTIONS is set, which injects ANSI codes inside option names
# (e.g. "--since/--until"), so disable it for deterministic help text.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["COLUMNS"] = "200"
os.environ["_TYPER_FORCE_DISABLE_TERMINAL"] = "1"

from openeternal.infrastructure.verification import (
    IsolatedEnvironment,
    create_isolated_environment,
    remove_owned_path,
)

_ISOLATED_RUN: IsolatedEnvironment = create_isolated_environment()
os.environ.update(_ISOLATED_RUN.env)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Remove only this pytest session's temporary verification run."""

    del session, exitstatus
    try:
        from loguru import logger

        logger.remove()
    except Exception:
        pass
    try:
        from openeternal.infrastructure.db.connection import reset_db_runtime

        reset_db_runtime()
    except Exception:
        pass
    last_error: Exception | None = None
    for _attempt in range(5):
        try:
            remove_owned_path(_ISOLATED_RUN.roots.run, run_root=_ISOLATED_RUN.roots.run.parent)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.2)
    if last_error is not None:
        raise last_error


@pytest.fixture(autouse=True)
def _clear_person_card_cache():
    """Clear the in-memory PersonCard cache before each test."""
    from openeternal.core.recall.person_card import invalidate_person_card_cache

    invalidate_person_card_cache()
    yield
    invalidate_person_card_cache()
