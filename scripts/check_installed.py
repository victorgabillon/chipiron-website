"""Exercise the installed website and engine from outside the source checkout."""

import json
import sysconfig
from pathlib import Path

import chipiron

import flaskapp
from flaskapp.flask_app import app


def main():
    site_packages = Path(sysconfig.get_path("purelib")).resolve()
    origins = {}
    for package in (flaskapp, chipiron):
        origin = Path(package.__file__).resolve()
        assert origin.is_relative_to(site_packages), origin
        origins[package.__name__] = str(origin)
    assert not Path.cwd().joinpath("flaskapp").exists()
    client = app.test_client()
    for path in (
        "/",
        "/about",
        "/morpion",
        "/static/morpion.js",
        "/static/morpion.css",
        "/static/morpion-example.json",
        "/ecosystem",
        "/healthz",
        "/readyz",
        "/static/main.css",
        "/static/encore.css",
        "/static/encore.js",
        "/static/family/illustrations/encore-family.webp",
        "/static/family/illustrations/encore-poster.webp",
        "/static/scripts.js",
        "/static/Chipiron.svg",
        "/static/Chipiron-horizontal.svg",
        "/static/family/brand/wordmark.svg",
        "/static/family/brand/Parsley.svg",
        "/static/family/illustrations/chipiron-search.webp",
        "/static/family/pieces/wn.svg",
        "/static/family/pieces/bk.svg",
        "/static/family/fonts/Manrope_700Bold.ttf",
    ):
        response = client.get(path)
        assert response.status_code == 200 and response.data, path
    morpion = client.post("/api/morpion/position", json={"moves": []})
    assert morpion.status_code == 200 and morpion.json["legal_count"] == 28
    disjoint = client.post("/api/morpion/position", json={"moves": [], "variant": "5D"})
    assert disjoint.status_code == 200 and disjoint.json["variant"] == "5D"
    assert disjoint.json["legal_count"] == 28
    move = disjoint.json["legal_moves"][0]["action"]
    moved = client.post("/api/morpion/position", json={"moves": [move], "variant": "5D"})
    assert moved.status_code == 200 and moved.json["variant"] == "5D"
    assert len(moved.json["points"]) == 37
    sample = client.get("/static/morpion-example.json").json
    final = client.post("/api/morpion/position", json={"moves": sample["moves"]})
    assert final.status_code == 200 and final.json["terminal"] and len(final.json["points"]) == 120
    samples = []
    for game, side in (
        ("chess", "black"),
        ("checkers", "black"),
        ("chess", "white"),
        ("checkers", "white"),
    ):
        initial = client.post("/api/position", json={"game": game, "moves": []}).json
        moves = [initial["legal_moves"][0]["name"]] if side == "black" else []
        before = client.post("/api/position", json={"game": game, "moves": moves}).json
        response = client.post(
            "/api/move", json={"game": game, "moves": moves, "include_evidence": True}
        )
        assert response.status_code == 200, response.json
        result = response.json
        assert result["moves"][-1] in {move["name"] for move in before["legal_moves"]}
        assert result["turn"] == ("white" if side == "black" else "black")
        evidence = result["search"]["evidence"]
        assert evidence["moves"] == moves and evidence["perspective"] == "white"
        assert evidence["source"] == "released_recommendation"
        assert any(
            candidate["selected"] and candidate["move"] == result["moves"][-1]
            for candidate in evidence["candidates"]
        )
        samples.append({"game": game, "moves": result["moves"], "search": result["search"]})
    print(
        json.dumps(
            {
                "status": "passed",
                "cwd": str(Path.cwd()),
                "package_origins": origins,
                "identity": client.get("/version").json,
                "samples": samples,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
