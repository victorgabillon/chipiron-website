"""Detached released Recommendation values and the opt-in HTTP contract."""

import json
from enum import Enum

import pytest
from valanga import Color
from valanga.evaluations import Certainty, Value
from valanga.over_event import Outcome, OverEvent
from valanga.policy import Recommendation

from flaskapp.evidence import MAX_CANDIDATES, MAX_EVIDENCE_BYTES, recommendation_evidence
from flaskapp.flask_app import create_app
from flaskapp.games import build_position


def evidence(recommendation, *, moves=None, legal=None):
    return recommendation_evidence(
        recommendation,
        "chess",
        ["e2e4"] if moves is None else moves,
        build_position("chess", ["e2e4"]).legal() if legal is None else legal,
    )


def test_released_values_keep_distinct_root_candidate_and_exact_semantics():
    class End(Enum):
        CHECKMATE = 1

    selected = Value(1.0, Certainty.FORCED, OverEvent(Outcome.WIN, End.CHECKMATE, Color.WHITE))
    result = evidence(
        Recommendation(
            "e7e5",
            evaluation=Value(0.1, Certainty.ESTIMATE),
            branch_evals={"e7e5": selected, "c7c5": Value(-0.2, Certainty.ESTIMATE)},
        )
    )
    assert result["root_value"] == {"score": 0.1, "certainty": "estimate"}
    assert result["perspective"] == "white" and result["scale"] == "neural_estimate"
    assert result["moves"] == ["e2e4"]
    assert result["candidates"][0] == {
        "move": "e7e5",
        "label": "e5",
        "selected": True,
        "value": {
            "score": 1.0,
            "certainty": "forced",
            "exact": {"outcome": "win", "termination": "checkmate", "winner": "white"},
        },
    }
    assert result["serialization_ms"] >= 0
    assert "pv" not in result and "positions" not in result
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_only_finite_reported_legal_candidates_are_retained_without_inference():
    result = evidence(
        Recommendation(
            "e7e5",
            branch_evals={
                "e7e5": Value(float("nan"), Certainty.ESTIMATE),
                "c7c5": Value(float("inf"), Certainty.ESTIMATE),
                "g8f6": Value(0.2, Certainty.ESTIMATE),
                "e2e5": Value(0.9, Certainty.ESTIMATE),
            },
        )
    )
    assert result["candidates"] == [
        {
            "move": "g8f6",
            "label": "Nf6",
            "selected": False,
            "value": {"score": 0.2, "certainty": "estimate"},
        }
    ]
    assert "root_value" not in result
    missing = evidence(Recommendation("e7e5"))
    assert missing["candidates"] == [] and "root_value" not in missing


def test_candidate_and_encoded_byte_limits_preserve_reported_selection():
    legal = [{"name": str(i), "label": "label"} for i in range(90)]
    recommendation = Recommendation(
        "89", branch_evals={str(i): Value(i / 100, Certainty.ESTIMATE) for i in range(90)}
    )
    result = evidence(recommendation, legal=legal)
    assert len(result["candidates"]) == MAX_CANDIDATES and result["truncated"]
    assert result["candidates"][0]["move"] == "89" and result["candidates"][0]["selected"]
    result = evidence(recommendation, legal=legal, moves=["x" * 100] * 135)
    assert result["truncated"] and result["candidates"][0]["selected"]
    assert len(json.dumps(result).encode()) <= MAX_EVIDENCE_BYTES
    assert evidence(recommendation, legal=legal, moves=["x" * 100] * 512) is None


def test_checkers_uses_readable_labels_and_its_own_material_scale():
    legal = build_position("checkers", []).legal()
    move = legal[0]
    result = recommendation_evidence(
        Recommendation(move["name"], branch_evals={move["name"]: Value(2, Certainty.ESTIMATE)}),
        "checkers",
        [],
        legal,
    )
    assert result["scale"] == "material" and result["perspective"] == "white"
    assert result["candidates"][0]["label"] == move["label"]


def test_move_opt_in_is_strict_and_default_preserves_existing_search_callable():
    calls = []

    def search(game, moves, **options):
        calls.append((game, moves, options))
        result = {"move": "e7e5"}
        if options.get("include_evidence"):
            result["evidence"] = evidence(Recommendation("e7e5"))
        return result

    client = create_app({"TESTING": True, "SEARCH": search}).test_client()
    for option in ({}, {"include_evidence": False}):
        reply = client.post("/api/move", json={"moves": ["e2e4"], **option})
        assert reply.status_code == 200 and "evidence" not in reply.json["search"]
        assert calls[-1] == ("chess", ["e2e4"], {})
    reply = client.post("/api/move", json={"moves": ["e2e4"], "include_evidence": True})
    assert reply.status_code == 200 and reply.json["search"]["evidence"]["moves"] == ["e2e4"]
    assert calls[-1][2] == {"include_evidence": True}
    assert (
        client.post("/api/position", json={"moves": ["e2e4"], "include_evidence": True}).status_code
        == 400
    )


@pytest.mark.parametrize("option", [None, 0, 1, "true", [], {}])
def test_invalid_opt_in_never_launches_search(option):
    def unexpected(*_args, **_kwargs):
        pytest.fail("Invalid evidence option launched a search")

    client = create_app({"TESTING": True, "SEARCH": unexpected}).test_client()
    assert (
        client.post("/api/move", json={"moves": ["e2e4"], "include_evidence": option}).status_code
        == 400
    )
