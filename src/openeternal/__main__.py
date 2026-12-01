"""OpenEternal CLI 入口

Usage:
    python -m openeternal [command] [options]
    openeternal [command] [options]
"""

from __future__ import annotations

from openeternal.cli.app import app


def main() -> None:
    """CLI 主入口"""
    app()


if __name__ == "__main__":
    main()
