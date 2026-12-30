"""The web adapter validates with released rules; it never invokes a player."""

import json
import re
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


@pytest.mark.parametrize(
    ("prefix", "dot", "count"), [(17, [1, -1], 5), (21, [-3, 0], 3), (24, [-1, -3], 4)]
)
def test_replay_exposes_every_line_through_a_shared_dot(client, prefix, dot, count):
    sample = json.loads(Path("flaskapp/static/morpion-example.json").read_text())
    reply = client.post(
        "/api/morpion/position", json={"moves": sample["moves"][:prefix], "variant": "5T"}
    )
    assert reply.status_code == 200
    actions = {tuple(m["action"]) for m in reply.json["legal_moves"] if m["added"] == dot}
    assert len(actions) == count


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
        # Only the single-move example loses a shared-endpoint option under 5D.
        assert len(choices) == (1 if variant == "5D" and len(moves) == 1 else count)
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


@pytest.mark.parametrize("variant", ["5T", "5D"])
@pytest.mark.parametrize("count", ["3", "4", "6", "7", "8", "crowded"])
def test_quick_play_dense_choices_are_all_released_actions(client, variant, count):
    sample = json.loads(Path("tests/morpion-quick-play-positions.json").read_text())[count]
    if count == "crowded":
        sample = sample[variant]
        count = "20" if variant == "5T" else "19"
    for prefix in range(len(sample["moves"]) + 1):
        reply = client.post(
            "/api/morpion/position", json={"moves": sample["moves"][:prefix], "variant": variant}
        )
        assert reply.status_code == 200, reply.json
    choices = [move for move in reply.json["legal_moves"] if move["added"] == sample["dot"]]
    assert len(choices) == int(count)
    assert len({tuple(move["action"]) for move in choices}) == int(count)
    assert len({(move["action"][0], move["action"][3]) for move in choices}) == int(count)
    for move in choices:
        played = client.post(
            "/api/morpion/position",
            json={"moves": sample["moves"] + [move["action"]], "variant": variant},
        )
        assert played.status_code == 200, played.json
        assert played.json["moves"][-1] == move["action"]


def test_crowded_browser_histories_match_released_rule_fixtures():
    source = Path("flaskapp/static/morpion.js").read_text()
    match = re.search(r"const crowdedPositions = (.*?);", source, re.DOTALL)
    assert match is not None
    fixtures = json.loads(Path("tests/morpion-quick-play-positions.json").read_text())["crowded"]
    assert json.loads(match[1]) == fixtures
    assert len(fixtures["5T"]["moves"]) == 55
    assert len(fixtures["5D"]["moves"]) == 42
    assert fixtures["5T"]["moves"] != fixtures["5D"]["moves"]
