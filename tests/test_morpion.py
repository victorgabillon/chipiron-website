"""The web adapter validates with released rules; it never invokes a player."""

import json
from pathlib import Path

import pytest
from atomheart.games.morpion import MorpionDynamics, Variant, initial_state

from flaskapp.flask_app import create_app
from flaskapp.morpion import ADMISSION


@pytest.fixture
def client():
    def no_search(*_args, **_kwargs):
        pytest.fail("Human Morpion must never start an engine search")

    return create_app({"TESTING": True, "SEARCH": no_search}).test_client()


def test_raw_actions_and_real_replay_not_symmetry_representatives(client):
    initial = client.post("/api/morpion/position", json={"moves": []})
    assert initial.status_code == 200
    assert len(initial.json["original"]) == 36 and initial.json["legal_count"] == 28
    assert [tuple(x["action"]) for x in initial.json["legal_moves"]] == list(
        MorpionDynamics().all_legal_actions(initial_state())
    )
    move = initial.json["legal_moves"][0]["action"]
    result = client.post("/api/morpion/position", json={"moves": [move]})
    assert result.status_code == 200 and len(result.json["points"]) == 37
    assert result.json["moves"] == [move] and result.json["variant"] == "5T"
    assert client.post("/api/morpion/position", json={"moves": [move, move]}).status_code == 400
    assert client.post("/api/morpion/position", json={"moves": []}).json == initial.json


def test_reconstructed_example_complete_and_critical_prefixes(client):
    sample = json.loads(Path("flaskapp/static/morpion-example.json").read_text())
    assert "not a verified" in sample["provenance"]
    assert len(sample["moves"]) == 84
    for count, legal in ((46, 3), (47, 6), (48, 10), (84, 0)):
        result = client.post("/api/morpion/position", json={"moves": sample["moves"][:count]})
        assert result.status_code == 200
        assert result.json["legal_count"] == legal
        assert len(result.json["points"]) == 36 + count
        assert result.json["terminal"] is (count == 84)
        assert not result.json["limit_reached"]


def test_disjoint_variant_uses_released_rules_and_cannot_replay_touching_lines(client):
    dynamics = MorpionDynamics()
    state = initial_state(Variant.DISJOINT_5D)
    initial = client.post("/api/morpion/position", json={"moves": [], "variant": "5D"})
    assert initial.status_code == 200 and initial.json["variant"] == "5D"
    assert initial.json["legal_count"] == 28 and len(initial.json["original"]) == 36
    move = initial.json["legal_moves"][0]["action"]
    state = dynamics.next_state(state, tuple(move))
    moved = client.post("/api/morpion/position", json={"moves": [move], "variant": "5D"})
    assert moved.status_code == 200 and moved.json["variant"] == "5D"
    assert [tuple(x["action"]) for x in moved.json["legal_moves"]] == list(
        dynamics.all_legal_actions(state)
    )
    touching = client.post("/api/morpion/position", json={"moves": [move], "variant": "5T"})
    # The example's eleventh move shares the third line's endpoint at (-1, -2).
    moves = json.loads(Path("flaskapp/static/morpion-example.json").read_text())["moves"][:11]
    assert (
        client.post(
            "/api/morpion/position", json={"moves": moves[:10], "variant": "5D"}
        ).status_code
        == 200
    )
    for variant, status in (("5T", 200), ("5D", 400)):
        result = client.post("/api/morpion/position", json={"moves": moves, "variant": variant})
        assert result.status_code == status
    # Omission remains the old 5T contract; requests never change global rule state.
    default = client.post("/api/morpion/position", json={"moves": [move]})
    assert default.json == touching.json


@pytest.mark.parametrize(
    ("moves", "dot", "count"),
    [
        ([[0, -5, -2, 4]], [0, -2], 2),
        (
            [[2, -5, 0, 2], [2, 0, -5, 2], [1, -2, -5, 4], [0, 0, 1, 0], [2, -3, -2, 2]],
            [0, -1],
            2,
        ),
        (
            [
                [1, -2, -5, 4],
                [0, 0, 1, 0],
                [2, -5, 0, 2],
                [0, -5, -2, 4],
                [2, -3, -2, 2],
                [1, 1, 0, 0],
            ],
            [0, -1],
            2,
        ),
        (
            [
                [0, -5, -2, 4],
                [1, -2, -5, 4],
                [2, 0, -5, 2],
                [0, 0, 1, 0],
                [2, -3, -2, 2],
                [3, -2, 1, 2],
                [2, -2, -3, 3],
            ],
            [1, -1],
            5,
        ),
    ],
    ids=["same-row", "same-diagonal", "crossing-lines", "five-alternatives"],
)
def test_board_choice_practice_uses_real_legal_histories(client, moves, dot, count):
    for variant in ("5T", "5D"):
        reply = client.post("/api/morpion/position", json={"moves": moves, "variant": variant})
        assert reply.status_code == 200
        choices = [move for move in reply.json["legal_moves"] if move["added"] == dot]
        if variant == "5T":
            assert len(choices) == count
        elif len(moves) == 1:
            assert len(choices) == 1  # 5D removes the shared-endpoint alternative.
        for choice in choices:
            result = client.post(
                "/api/morpion/position",
                json={"moves": [*moves, choice["action"]], "variant": variant},
            )
            assert result.status_code == 200


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {},
        {"moves": [], "variant": "4T"},
        {"moves": [], "variant": None},
        {"moves": [], "variant": []},
        {"moves": [], "variant": True},
        {"moves": [], "variant": "5d"},
        {"moves": [], "variant": "5D", "extra": 1},
        {"moves": "bad"},
        {"moves": [[True, 0, 0, 1]]},
        {"moves": [[0, 0.0, 0, 1]]},
        {"moves": [[4, 0, 0, 1]]},
        {"moves": [[0, 0, 0, 5]]},
        {"moves": [[0, 65, 0, 1]]},
        {"moves": [[0, 0, 0]]},
        {"moves": [[0, 0, 0, 1]] * 257},
        {"moves": [[0, 0, 0, 1]]},
    ],
)
def test_invalid_history_refused(client, data):
    assert client.post("/api/morpion/position", json=data).status_code == 400


@pytest.mark.parametrize("variant", ["5T", "5D"])
def test_bounded_admission_released_and_assets_preserve_production_csp(client, variant):
    assert ADMISSION.acquire(blocking=False)
    try:
        assert (
            client.post("/api/morpion/position", json={"moves": [], "variant": variant}).status_code
            == 429
        )
    finally:
        ADMISSION.release()
    assert (
        client.post("/api/morpion/position", json={"moves": [], "variant": variant}).status_code
        == 200
    )
    for path in (
        "/morpion",
        "/static/morpion.js",
        "/static/morpion.css",
        "/static/morpion-example.json",
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert "'unsafe-inline'" not in response.headers["Content-Security-Policy"]
    assert b"not a verified Chipiron research record" in client.get("/morpion").data
