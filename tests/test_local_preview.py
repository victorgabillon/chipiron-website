"""No engine runs: local mode boundaries, metadata reload and production separation."""

from pathlib import Path

import pytest

from flaskapp.flask_app import create_app
from flaskapp.games import QUALIFIED_SEARCH_BUDGETS, build_position
from flaskapp.search import search
from scripts.local_preview import create_preview, revision


@pytest.mark.parametrize("game", ["chess", "checkers"])
def test_deterministic_simulation_keeps_rules_and_budget_gate(game):
    client = create_preview().test_client()
    moves = [build_position(game, []).legal()[0]["name"]]
    request = {"game": game, "moves": moves, "include_evidence": True, "search_budget": 500}
    first = client.post("/api/move", json=request)
    assert first.status_code == 200
    assert first.json == client.post("/api/move", json=request).json
    result = first.json["search"]
    assert result["simulated"] and result["tree_branch_limit"] == 500
    assert result["evidence"]["source"] == "local_simulation"
    assert all(
        candidate["value"]["certainty"] == "estimate"
        for candidate in result["evidence"]["candidates"]
    )
    assert build_position(game, first.json["moves"]).response()["moves"] == first.json["moves"]
    for budget in (2000, True, "500", 500.0, None):
        assert (
            client.post("/api/move", json={**request, "search_budget": budget}).status_code == 400
        )
    candidate = client.post("/api/move", json={**request, "search_budget": 1000})
    assert candidate.status_code == (200 if game == "chess" else 400)
    if game == "chess":
        assert candidate.json["search"]["simulated"]
        assert candidate.json["search"]["tree_branch_limit"] == 1000
    assert (
        client.post("/api/move", json={**request, "moves": [], "search_budget": 1000}).status_code
        == 400
    )
    assert QUALIFIED_SEARCH_BUDGETS == {"chess": (500, 1000), "checkers": (500,)}


def test_loopback_origin_mode_and_production_boundaries():
    app = create_preview()
    client = app.test_client()
    assert not app.debug and app.config["TEMPLATES_AUTO_RELOAD"]
    assert client.get("/", headers={"Host": "example.org"}).status_code == 400
    assert client.get("/", headers={"Origin": "https://example.org"}).status_code == 403
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/__preview__/status").json["mode"] == "simulated"
    page = client.get("/")
    assert b"SIMULATED moves, scores and timings" in page.data
    assert page.headers["Cache-Control"] == "no-store"
    assert "'unsafe-inline'" not in page.headers["Content-Security-Policy"]
    script = client.get("/static/scripts.js")
    assert b'evidence.source === "local_simulation"' in script.data
    real = create_preview("engine")
    assert real.config["SEARCH"] is search  # Same real owner, limits and semaphore.
    assert b"REAL installed Chipiron" in real.test_client().get("/").data
    production = create_app().test_client()
    assert production.get("/__preview__/status").status_code == 404
    assert b"local-preview" not in production.get("/").data
    original = Path("flaskapp/static/scripts.js").read_bytes()
    assert real.test_client().get("/static/scripts.js").data == original
    assert production.get("/static/scripts.js").data == original


@pytest.mark.parametrize(
    "name", ["templates/page.html", "static/main.css", "static/app.js", "static/art.svg"]
)
def test_reload_detects_save_addition_and_removal(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    empty = revision((tmp_path,), "simulated")
    path.write_text("first")
    added = revision((tmp_path,), "simulated")
    path.write_text("second")
    saved = revision((tmp_path,), "simulated")
    assert len({empty, added, saved}) == 3
    assert saved != revision((tmp_path,), "engine")
    path.unlink()
    assert revision((tmp_path,), "simulated") == empty
