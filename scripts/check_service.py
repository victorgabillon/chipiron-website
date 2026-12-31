"""Bounded HTTP consumer check; also runs inside the network-disabled image."""

import argparse
import json
import math
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def check(
    base,
    expected_commit,
    *,
    concurrent=False,
    cloud_concurrent=False,
    engine_version=None,
    evidence=False,
    family_assets=False,
    morpion=False,
    morpion_5d=False,
    both_sides=False,
):
    def request(path, data=None):
        req = urllib.request.Request(
            base.rstrip("/") + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json"} if data is not None else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as reply:
                raw = reply.read()
                return reply.status, json.loads(raw) if path.startswith(
                    ("/api/", "/version")
                ) else raw
        except urllib.error.HTTPError as error:
            raw = error.read()
            return error.code, json.loads(raw) if path.startswith(("/api/", "/version")) else raw

    first_http_ms = None
    # Public Cloud Run reserves some z-ending paths. Local readiness/hash checks
    # remain in check_container/check_installed; real replies prove readiness here.
    paths = ["/", "/about", "/static/main.css", "/static/scripts.js"]
    if family_assets:
        paths += ["/ecosystem", "/static/family/brand/wordmark.svg"]
        paths += [
            f"/static/family/brand/{mascot}.svg"
            for mascot in ("Chipiron", "Anemone", "Coral", "Atomheart", "Valanga", "Parsley")
        ]
        paths += [
            f"/static/family/pieces/{color}{piece}.svg" for color in "wb" for piece in "pnrbqk"
        ]
        paths += [
            f"/static/family/fonts/{font}.ttf"
            for font in (
                "Manrope_700Bold",
                "DMSans_400Regular",
                "DMSans_700Bold",
                "DMMono_400Regular",
            )
        ]
    if morpion or morpion_5d:
        paths += [
            "/morpion",
            "/static/morpion.js",
            "/static/morpion.css",
            "/static/morpion-example.json",
        ]
    for path in paths:
        started = time.monotonic()
        status, content = request(path)
        if first_http_ms is None:
            first_http_ms = round((time.monotonic() - started) * 1000, 2)
        assert status == 200 and content, (path, status)
        # Older rollback targets predate this illustration. Require it whenever
        # the served Learn page references it, using the existing asset gate.
        illustration = "/static/family/illustrations/chipiron-search.webp"
        if family_assets and path == "/about" and illustration.encode() in content:
            paths.append(illustration)
        if family_assets and path == "/ecosystem" and b"encore-family.webp" in content:
            paths += [
                "/static/encore.css",
                "/static/encore.js",
                "/static/family/illustrations/encore-family.webp",
                "/static/family/illustrations/encore-poster.webp",
            ]
    if morpion or morpion_5d:
        code, initial = request("/api/morpion/position", {"moves": []})
        assert code == 200 and initial["legal_count"] == 28 and len(initial["points"]) == 36
        code, moved = request(
            "/api/morpion/position", {"moves": [initial["legal_moves"][0]["action"]]}
        )
        assert code == 200 and len(moved["points"]) == 37
    if morpion_5d:
        code, initial = request("/api/morpion/position", {"moves": [], "variant": "5D"})
        assert code == 200 and initial["variant"] == "5D" and initial["legal_count"] == 28
        code, moved = request(
            "/api/morpion/position",
            {"moves": [initial["legal_moves"][0]["action"]], "variant": "5D"},
        )
        assert code == 200 and moved["variant"] == "5D" and len(moved["points"]) == 37
    _, identity = request("/version")
    assert identity["website_commit"] == expected_commit, identity
    if engine_version is not None:
        assert identity["engine_version"] == engine_version, identity
    assert request("/api/move", {"game": "chess", "moves": ["e2e5"]})[0] == 400
    samples = []
    cases = [("chess", "black"), ("checkers", "black"), ("chess", "black")]
    if both_sides:
        cases += [("chess", "white"), ("checkers", "white")]
    for game, side in cases:
        _, initial = request("/api/position", {"game": game, "moves": []})
        moves = [initial["legal_moves"][0]["name"]] if side == "black" else []
        _, before = request("/api/position", {"game": game, "moves": moves})
        started = time.monotonic()
        payload = {"game": game, "moves": moves}
        if evidence:
            payload["include_evidence"] = True
        status, result = request("/api/move", payload)
        elapsed = round((time.monotonic() - started) * 1000, 2)
        assert status == 200, (status, result)
        assert result["moves"][-1] in {move["name"] for move in before["legal_moves"]}
        assert result["turn"] == ("white" if side == "black" else "black")
        assert result["search"]["tree_branch_limit"] == 500
        if evidence:
            observed = result["search"]["evidence"]
            assert observed["schema_version"] == 1
            assert observed["source"] == "released_recommendation"
            assert observed["game"] == game and observed["moves"] == moves
            assert observed["perspective"] == "white"
            assert len(observed["candidates"]) <= 32
            assert len(json.dumps(observed).encode()) <= 16384
            legal = {move["name"] for move in before["legal_moves"]}
            assert all(
                candidate["move"] in legal and math.isfinite(candidate["value"]["score"])
                for candidate in observed["candidates"]
            )
            assert any(
                candidate["selected"] and candidate["move"] == result["moves"][-1]
                for candidate in observed["candidates"]
            )
        samples.append({"game": game, "http_ms": elapsed, **result["search"]})
    statuses = []
    if concurrent or cloud_concurrent:
        # A single local instance must refuse simultaneous searches, then recover.
        _, position = request("/api/position", {"game": "chess", "moves": ["e2e4"]})
        legal = {move["name"] for move in position["legal_moves"]}
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(request, "/api/move", {"game": "chess", "moves": ["e2e4"]})
                for _ in range(2)
            ]
            replies = [future.result() for future in futures]
            statuses = sorted(status for status, _ in replies)
        assert statuses in ([[200, 429], [200, 200]] if cloud_concurrent else [[200, 429]]), (
            statuses
        )
        for status, result in replies:
            if status == 200:
                assert result["moves"][-1] in legal and result["turn"] == "white", result
        status, recovered = request("/version")
        assert status == 200 and recovered == identity
    return {
        "identity": identity,
        "assets_checked": paths,
        "first_http_ms": first_http_ms,
        "samples": samples,
        "concurrent_statuses": statuses,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("commit")
    parser.add_argument("--concurrent", action="store_true")
    parser.add_argument("--both-sides", action="store_true")
    parser.add_argument(
        "--morpion", action="store_true", help="Require the human 5T page and rules"
    )
    parser.add_argument(
        "--morpion-5d", action="store_true", help="Require both human Morpion variants"
    )
    parser.add_argument("--evidence", action="store_true", help="Require W6 recommendation values")
    parser.add_argument(
        "--family-assets", action="store_true", help="Require family artwork and fonts"
    )
    parser.add_argument(
        "--cloud-concurrent", action="store_true", help="Two instances may both reply"
    )
    parser.add_argument(
        "--engine-version", help="Expected released version from the tested receipt"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            check(
                args.url,
                args.commit,
                concurrent=args.concurrent,
                both_sides=args.both_sides,
                cloud_concurrent=args.cloud_concurrent,
                engine_version=args.engine_version,
                evidence=args.evidence,
                family_assets=args.family_assets,
                morpion=args.morpion,
                morpion_5d=args.morpion_5d,
            ),
            indent=2,
        )
    )
