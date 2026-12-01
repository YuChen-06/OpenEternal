"""Shared JSON helpers."""

from __future__ import annotations

import json
from functools import partial

#: json.dumps with ensure_ascii=False — Chinese-friendly default.
json_dumps = partial(json.dumps, ensure_ascii=False)
