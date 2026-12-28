"""Bounded presentation of values already returned by a released Recommendation.

No search, successor expansion or inferred principal variation belongs here.
"""

import json
import math
import time
from collections.abc import Mapping
from numbers import Real

MAX_CANDIDATES = 32
MAX_EVIDENCE_BYTES = 16384


def _enum_name(value):
    name = getattr(value, "name", None)
    return name.lower() if isinstance(name, str) else None


def _value(value):
    if value is None:
        return None
    score = getattr(value, "score", None)
    certainty = _enum_name(getattr(value, "certainty", None))
    if (
        isinstance(score, bool)
        or not isinstance(score, Real)
        or not math.isfinite(score)
        or certainty not in {"estimate", "terminal", "forced"}
    ):
        return None
    result = {"score": float(score), "certainty": certainty}
    event = getattr(value, "over_event", None)
    if certainty != "estimate" and event is not None:
        outcome = _enum_name(getattr(event, "outcome", None))
        if outcome in {"win", "loss", "draw"}:
            exact = {"outcome": outcome}
            termination = _enum_name(getattr(event, "termination", None))
            if termination is not None and len(termination) <= 64:
                exact["termination"] = termination
            winner = _enum_name(getattr(event, "winner", None))
            if winner in {"white", "black"}:
                exact["winner"] = winner
            result["exact"] = exact
    return result


def recommendation_evidence(recommendation, game, moves, legal):
    """Detach allowlisted primitives, retaining the selected reported candidate.

    The full pre-reply history ties previews to their actual source position.
    The byte ceiling includes that history, all metadata and measured serialization
    time. If even the metadata cannot fit, evidence is unavailable for this reply.
    Callers omit malformed optional evidence without failing the legal move.
    """
    started = time.monotonic()
    payload = {
        "schema_version": 1,
        "source": "released_recommendation",
        "game": game,
        "moves": moves.copy(),
        "perspective": "white",
        "scale": "neural_estimate" if game == "chess" else "material",
        "candidates": [],
        "truncated": False,
        "serialization_ms": 0,
    }
    root = _value(getattr(recommendation, "evaluation", None))
    if root is not None:
        payload["root_value"] = root
    reported = getattr(recommendation, "branch_evals", None)
    if isinstance(reported, Mapping):
        selected = recommendation.recommended_name
        # Legal moves, labels and source history come from the rules adapter.
        # Iterating the legal set bounds work even if a mapping is malformed.
        ordered = sorted(legal, key=lambda move: move["name"] != selected)
        for move in ordered:
            value = _value(reported.get(move["name"]))
            if value is None:
                continue
            if len(payload["candidates"]) >= MAX_CANDIDATES:
                payload["truncated"] = True
                break
            payload["candidates"].append(
                {
                    "move": move["name"],
                    "label": move["label"],
                    "value": value,
                    "selected": move["name"] == selected,
                }
            )
    while True:
        # Include the first JSON encoding in the reported presentation cost.
        json.dumps(payload, allow_nan=False).encode()
        payload["serialization_ms"] = round((time.monotonic() - started) * 1000, 3)
        if len(json.dumps(payload, allow_nan=False).encode()) <= MAX_EVIDENCE_BYTES:
            return payload
        if not payload["candidates"]:
            return None
        if payload["candidates"].pop()["selected"]:
            # Never display a truncated set that dropped a reported selection.
            return None
        payload["truncated"] = True
