from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum


class PiiType(str, Enum):
    EMAIL = "email"
    PHONE = "phone"
    ID_CARD = "id_card"
    BANK_CARD = "bank_card"


class PiiAction(str, Enum):
    BLOCK = "block"
    PASS = "pass"
    PASS_WITH_FLAG = "pass_with_flag"


class PiiMode(str, Enum):
    STRICT = "strict"
    RELAXED = "relaxed"


_EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?86)?1[3-9]\d{9}(?!\d)")
_ID_CARD_18_RE = re.compile(r"(?<!\d)\d{17}[0-9Xx](?!\d)")
_ID_CARD_15_RE = re.compile(r"(?<!\d)\d{15}(?!\d)")
_BANK_CARD_CANDIDATE_RE = re.compile(r"(?<!\d)\d{13,19}(?!\d)")


def _luhn_ok(num: str) -> bool:
    digits = [ord(c) - 48 for c in num if "0" <= c <= "9"]
    if len(digits) != len(num):
        return False
    total = 0
    parity = len(digits) % 2
    for i, d in enumerate(digits):
        if i % 2 == parity:
            d2 = d * 2
            total += d2 - 9 if d2 > 9 else d2
        else:
            total += d
    return total % 10 == 0


def detect_pii_types(text: str) -> set[PiiType]:
    t = text.strip()
    if not t:
        return set()

    hits: set[PiiType] = set()
    if _EMAIL_RE.search(t):
        hits.add(PiiType.EMAIL)
    if _PHONE_RE.search(t):
        hits.add(PiiType.PHONE)
    if _ID_CARD_18_RE.search(t) or _ID_CARD_15_RE.search(t):
        hits.add(PiiType.ID_CARD)

    for m in _BANK_CARD_CANDIDATE_RE.finditer(t):
        cand = m.group(0)
        if _luhn_ok(cand):
            hits.add(PiiType.BANK_CARD)
            break

    return hits


@dataclass(frozen=True)
class PiiDecision:
    action: PiiAction
    detected_types: set[PiiType]


def decide_pii_action(detected: set[PiiType], *, mode: PiiMode) -> PiiDecision | None:
    if not detected:
        return None

    if mode == PiiMode.RELAXED:
        return PiiDecision(action=PiiAction.PASS_WITH_FLAG, detected_types=detected)

    if PiiType.ID_CARD in detected or PiiType.BANK_CARD in detected:
        return PiiDecision(action=PiiAction.BLOCK, detected_types=detected)

    return PiiDecision(action=PiiAction.PASS_WITH_FLAG, detected_types=detected)


def detect_from_many(texts: Iterable[str]) -> set[PiiType]:
    detected: set[PiiType] = set()
    for t in texts:
        detected |= detect_pii_types(t)
    return detected
