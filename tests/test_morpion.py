"""The web adapter validates with released rules; it never invokes a player."""

import json
from pathlib import Path

import pytest
from atomheart.games.morpion import MorpionDynamics, initial_state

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
    "data",
    [
        None,
        [],
        {},
        {"moves": [], "variant": "5D"},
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


def test_bounded_admission_released_and_assets_preserve_production_csp(client):
    assert ADMISSION.acquire(blocking=False)
    try:
        assert client.post("/api/morpion/position", json={"moves": []}).status_code == 429
    finally:
        ADMISSION.release()
    assert client.post("/api/morpion/position", json={"moves": []}).status_code == 200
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
