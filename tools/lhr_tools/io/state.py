"""Candidate-state extraction from reasoning step text (E1 step 4, 2026-11-17).

The anchor metric compares *candidate states* (``state in correct``) and
measures whether the model locks onto a wrong candidate early. The binary
0/1 importer cannot express that: every step collapsed to "correct /
not-correct", so an early wrong candidate was indistinguishable from an
early clean step and the anchor rate was structurally forced to 0.

This module recovers a *candidate identity* per step from the raw
``step_text``: the numeric value the model is currently working with, in
priority order

1. ``assign`` — an explicit assignment ``b=21`` / ``n = 7`` (the model's
   declared working value);
2. ``boxed`` — ``\\boxed{70}`` (the final answer);
3. ``rhs``    — the right-hand side of a closed equation ``21+49 = 70``;
4. ``bare``   — the last standalone integer in the step.

Coefficients (``9(b+7)``), subscripts (``17_{b}``) and token-embedded
digits are rejected so they are never mistaken for a candidate.
"""

from __future__ import annotations

import re

#: kinds, in priority order (first present wins within one step).
KIND_PRIORITY = ("assign", "boxed", "rhs", "bare")

_NUM = r"(-?\d+(?:\.\d+)?)"
# A trailing backslash is a LaTeX delimiter (``b = 49\)``), not a token
# continuation — excluding it from the lookahead is what makes ``assign``
# win over ``bare`` on ``\(b = 49\).`` (RED, 2026-11-17).
_ASSIGN = re.compile(r"([A-Za-z])\s*=\s*" + _NUM + r"(?![\d.A-Za-z(])")
_BOXED = re.compile(r"\\boxed\{\s*([^{}]*)")
_RHS = re.compile(r"=\s*" + _NUM + r"(?![\d.A-Za-z(])")
_BARE = re.compile(r"(?<![\d.])" + _NUM + r"(?![\d.])")
_HTML = re.compile(r"</?[A-Za-z][^>]*>")


def normalize_answer(value: object) -> str | None:
    """Canonicalize an answer/candidate for equality comparison.

    Strips HTML tails (``70</p>``), ``$``/``\\boxed{...}`` wrappers, thousands
    separators and whitespace, then drops a trailing ``.0``.
    """
    if value is None:
        return None
    text = _HTML.sub("", str(value)).strip().strip("$").strip()
    boxed = re.fullmatch(r"\\boxed\{(.*)\}", text)
    if boxed:
        text = boxed.group(1)
    text = text.replace(",", "").replace(" ", "").replace("\\,", "")
    if re.fullmatch(r"[+-]?\d+\.0+", text):
        text = text.split(".")[0]
    if text.startswith("+"):
        text = text[1:]
    return text or None


def extract_state(step_text: object) -> tuple[str, str] | None:
    """Extract the step's candidate identity.

    Returns ``(kind, value)`` with ``kind`` in :data:`KIND_PRIORITY`, or
    ``None`` when the step carries no numeric candidate at all.
    """
    if not step_text:
        return None
    text = str(step_text)

    assigns = _ASSIGN.findall(text)
    if assigns:
        return ("assign", normalize_answer(assigns[-1][1]))

    boxed = _BOXED.findall(text)
    if boxed:
        value = normalize_answer(boxed[-1])
        if value is not None:
            return ("boxed", value)

    rhs = _RHS.findall(text)
    if rhs:
        return ("rhs", normalize_answer(rhs[-1]))

    bare = _BARE.findall(text)
    if bare:
        return ("bare", normalize_answer(bare[-1]))

    return None


def extract_state_value(step_text: object) -> str | None:
    """Convenience wrapper: just the candidate value (or ``None``)."""
    hit = extract_state(step_text)
    return hit[1] if hit else None
