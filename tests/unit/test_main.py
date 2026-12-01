"""Tests for openeternal.__main__"""

from __future__ import annotations

import importlib


def test_main_module_importable() -> None:
    """openeternal.__main__ can be imported without error."""
    mod = importlib.import_module("openeternal.__main__")
    assert mod is not None


def test_main_function_exists() -> None:
    """openeternal.__main__ exposes a callable main() function."""
    mod = importlib.import_module("openeternal.__main__")
    assert hasattr(mod, "main")
    assert callable(mod.main)


def test_main_calls_app(monkeypatch: object) -> None:
    """main() delegates to the typer app."""
    from unittest.mock import patch

    with patch("openeternal.__main__.app") as mock_app:
        from openeternal.__main__ import main

        main()
        mock_app.assert_called_once()
