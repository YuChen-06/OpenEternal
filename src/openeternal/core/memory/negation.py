"""Shared negation detection and claim-type compatibility utilities.

Consolidates logic previously duplicated across confidence.py, conflict.py,
relation_inference.py, and candidate_generator.py.
"""

from __future__ import annotations

# Asymmetric negation markers — if one claim contains a marker and the other
# does not, the pair is potentially contradictory.
NEGATION_MARKERS: tuple[str, ...] = (
    "not ",
    "don't ",
    "doesn't ",
    "never ",
    "no ",
    "不",
    "没有",
)

# Characters after "不" that form positive/intensifying words (not negation).
# 不错=good, 不愧=worthy, 不妨=might as well, 不断=continuously,
# 不仅=not only, 不但=not only, 不禁=cannot help, 不过=but/however,
# 不凡=extraordinary, 不止=more than
_NO_BU_SUFFIX: frozenset[str] = frozenset("错愧妨断仅但禁过凡止")

# Claim types that are mutually supporting (boundary ↔ preference).
BOUNDARY_PREFERENCE_PAIR = frozenset({"boundary", "preference"})


def has_negation(text: str) -> bool:
    """Return True if *text* contains any negation marker (case-insensitive)."""
    lower = text.lower()
    for marker in NEGATION_MARKERS:
        idx = lower.find(marker)
        if idx == -1:
            continue
        # "不" is a single char — exclude positive words like 不错/非常
        if marker == "不":
            after_idx = idx + len(marker)
            if after_idx < len(lower) and lower[after_idx] in _NO_BU_SUFFIX:
                continue
        return True
    return False


def is_contradictory_by_negation(left: str, right: str) -> bool:
    """Return True when exactly one side contains a negation marker.

    This is an MVP heuristic — both-sides negation (e.g. "not bad" vs
    "not good") is deliberately *not* flagged as contradictory.
    """
    return has_negation(left) != has_negation(right)


def is_type_compatible(left_type: str, right_type: str) -> bool:
    """Return True when two claim types should be considered relation-compatible.

    Rules:
    - Same type always compatible.
    - boundary ↔ preference pair is compatible.
    - All other cross-type pairs are incompatible.
    """
    if left_type == right_type:
        return True
    return frozenset({left_type, right_type}) == BOUNDARY_PREFERENCE_PAIR
