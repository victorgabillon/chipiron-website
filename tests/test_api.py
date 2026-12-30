"""Real Flask routes, including small released-engine integration checks."""

import pytest

from flaskapp.flask_app import create_app
from flaskapp.games import build_position
from flaskapp.identity import ENGINE_VERSION
from flaskapp.search import SearchBusy, SearchFailed


@pytest.fixture
def app():
    return create_app({"TESTING": True})


def test_assets_and_identity(app):
    client = app.test_client()
    for path in [
        "/",
        "/about",
        "/ecosystem",
        "/healthz",
        "/readyz",
        "/version",
        "/static/main.css",
        "/static/scripts.js",
    ]:
        assert client.get(path).status_code == 200
    for path in ("/static/Chipiron.svg", "/static/family/brand/wordmark.svg"):
        asset = client.get(path)
        assert asset.status_code == 200 and asset.mimetype == "image/svg+xml"
        for page in ("/", "/about"):
            assert path.encode() in client.get(page).data
    for game_color in ("w", "b"):
        for piece in "pnrbqk":
            asset = client.get(f"/static/family/pieces/{game_color}{piece}.svg")
            assert asset.status_code == 200 and asset.mimetype == "image/svg+xml"
    for mascot in ("Chipiron", "Anemone", "Coral", "Atomheart", "Valanga", "Parsley"):
        path = f"/static/family/brand/{mascot}.svg"
        assert client.get(path).status_code == 200
        assert path.encode() in client.get("/ecosystem").data
    assert client.get("/static/family/fonts/DMSans_400Regular.ttf").status_code == 200
    identity = client.get("/version").json
    assert identity["engine_version"] == ENGINE_VERSION
    assert identity["model_id"].endswith("@aca176fab32ff2d2e560b68b9bba07687ba08618")
    assert client.get("/test/echo").status_code == 404
    assert client.get("/move/any/").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"game": "bad"},
        {"moves": ["e2e5"]},
        {"moves": ["e2e4"] * 513},
        {"moves": [False]},
        {"moves": ["x" * 101]},
        {"game": "chess", "depth": 99},
    ],
)
def test_invalid_requests(app, payload):
    response = app.test_client().post("/api/position", json=payload)
    assert response.status_code == 400
    assert "error" in response.json


def test_turn_terminal_and_input_limits(app):
    client = app.test_client()
    assert (
        client.post("/api/move", json={"moves": ["f2f3", "e7e5", "g2g4", "d8h4"]}).status_code
        == 400
    )
    assert (
        client.post("/api/position", data="{", content_type="application/json").status_code == 400
    )
    assert (
        client.post("/api/position", data="x" * 17000, content_type="application/json").status_code
        == 413
    )


@pytest.mark.parametrize("error,code", [(SearchBusy("busy"), 429), (SearchFailed("failed"), 503)])
def test_search_error_contract(app, error, code):
    def fail(*_args):
        raise error

    app.config["SEARCH"] = fail
    response = app.test_client().post("/api/move", json={"game": "chess", "moves": ["e2e4"]})
    assert response.status_code == code
    assert response.json["error"] == str(error)


@pytest.mark.parametrize("game", ["chess", "checkers"])
@pytest.mark.parametrize(
    "budget", [None, True, False, 500.0, "500", [], {}, -1, 0, 501, 2000, 5000, 10000]
)
def test_unqualified_or_malformed_budget_never_launches_search(app, game, budget):
    def unexpected(*_args, **_kwargs):
        pytest.fail("Rejected budget launched a search")

    app.config["SEARCH"] = unexpected
    response = app.test_client().post(
        "/api/move", json={"game": game, "moves": [], "search_budget": budget}
    )
    assert response.status_code == 400
    assert "search_budget" in response.json["error"]


def test_budget_omission_preserves_callable_and_explicit_budget_is_forwarded(app):
    calls = []

    def fake_search(game, moves, **options):
        calls.append((game, moves, options))
        return {"move": "e7e5", "tree_branch_limit": options.get("search_budget", 500)}

    app.config["SEARCH"] = fake_search
    client = app.test_client()
    for options in ({}, {"search_budget": 500}, {"search_budget": 500, "include_evidence": True}):
        response = client.post("/api/move", json={"moves": ["e2e4"], **options})
        assert response.status_code == 200
        assert calls[-1] == ("chess", ["e2e4"], options)
        assert response.json["search"]["tree_branch_limit"] == 500
    assert client.post("/api/position", json={"search_budget": 500}).status_code == 400
    page = client.get("/").data
    assert b'data-budgets=\'{"checkers": [500], "chess": [500, 1000]}\'' in page


@pytest.mark.engine
@pytest.mark.parametrize("game", ["chess", "checkers"])
@pytest.mark.parametrize("side", ["white", "black"])
def test_released_engine_reply(app, game, side):
    first = build_position(game, []).legal()[0]["name"]
    moves = [first] if side == "black" else []
    before = build_position(game, moves)
    reply = app.test_client().post("/api/move", json={"game": game, "moves": moves})
    assert reply.status_code == 200, reply.json
    result = reply.json
    assert result["moves"][-1] in {move["name"] for move in before.legal()}
    assert result["turn"] == ("white" if side == "black" else "black")
    assert result["search"]["elapsed_ms"] >= 0
    assert result["search"]["tree_branch_limit"] == 500
    assert result["search"]["request_ms"] >= result["search"]["elapsed_ms"]


@pytest.mark.parametrize("game,moves", [("checkers", []), ("chess", [])])
def test_1000_refused_outside_qualified_chess_black_contract(app, game, moves):
    def unexpected(*args, **kwargs):
        pytest.fail("Unqualified side/budget launched search")

    app.config["SEARCH"] = unexpected
    response = app.test_client().post(
        "/api/move", json={"game": game, "moves": moves, "search_budget": 1000}
    )
    assert response.status_code == 400 and "search_budget" in response.json["error"]
