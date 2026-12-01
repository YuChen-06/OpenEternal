"""Standalone exploratory probe for the OpenRouter embedder path.

Safe-by-default:
- exits 0 with `skipped=true` when manual mode is disabled or keys/deps are missing
- avoids pytest import-time side effects
- prints machine-readable JSON so operators can distinguish skipped vs passed vs failed
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from openeternal.adapters.mem0_adapter import build_mem0_config_dict, load_mem0_config


def _print(payload: dict[str, object]) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok") or payload.get("skipped") else 1


def main() -> int:
    if os.getenv("OPENETERNAL_RUN_MANUAL_TESTS", "").strip() != "1":
        return _print(
            {
                "ok": False,
                "skipped": True,
                "reason": "manual_tests_disabled",
            }
        )

    load_dotenv(override=False)
    cfg = load_mem0_config()
    if cfg.embedder_provider != "openrouter":
        return _print(
            {
                "ok": False,
                "skipped": True,
                "reason": "unsupported_embedder_provider",
                "embedder_provider": cfg.embedder_provider,
            }
        )
    if not cfg.embedder_api_key:
        return _print(
            {
                "ok": False,
                "skipped": True,
                "reason": "missing_api_key",
            }
        )

    summary: dict[str, object] = {
        "ok": True,
        "skipped": False,
        "embedder_model": cfg.embedder_model,
        "embedder_base_url": cfg.embedder_base_url or "https://openrouter.ai/api/v1",
        "qdrant_path": cfg.qdrant_path,
    }

    try:
        from openai import OpenAI
    except ModuleNotFoundError:
        return _print(
            {
                **summary,
                "ok": False,
                "skipped": True,
                "reason": "missing_dep",
                "missing": ["openai"],
            }
        )

    try:
        client = OpenAI(
            base_url=cfg.embedder_base_url or "https://openrouter.ai/api/v1",
            api_key=cfg.embedder_api_key,
        )
        response = client.embeddings.create(
            input=["这是一个测试句子"],
            model=cfg.embedder_model,
        )
        summary["embedding"] = {
            "ok": True,
            "dimensions": len(response.data[0].embedding),
            "total_tokens": getattr(getattr(response, "usage", None), "total_tokens", None),
        }
    except Exception as exc:  # noqa: BLE001 - manual probe should surface a compact failure
        return _print(
            {
                **summary,
                "ok": False,
                "embedding": {
                    "ok": False,
                    "error": exc.__class__.__name__,
                    "message": str(exc)[:200],
                },
            }
        )

    try:
        from mem0 import Memory
    except ModuleNotFoundError:
        summary["mem0_write_smoke"] = {
            "ok": False,
            "skipped": True,
            "reason": "missing_dep",
            "missing": ["mem0"],
        }
        return _print(summary)

    try:
        mem0 = Memory.from_config(build_mem0_config_dict(cfg))
        result = mem0.add(
            [{"role": "user", "content": "我喜欢吃披萨"}],
            user_id="openeternal_manual_probe",
            agent_id="openeternal",
        )
        summary["mem0_write_smoke"] = {
            "ok": True,
            "result_count": len(result.get("results", [])) if isinstance(result, dict) else None,
        }
    except Exception as exc:  # noqa: BLE001 - manual probe should surface a compact failure
        return _print(
            {
                **summary,
                "ok": False,
                "mem0_write_smoke": {
                    "ok": False,
                    "error": exc.__class__.__name__,
                    "message": str(exc)[:200],
                },
            }
        )
    return _print(summary)


if __name__ == "__main__":
    sys.exit(main())
