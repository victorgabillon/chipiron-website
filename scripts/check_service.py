"""Bounded HTTP consumer check; also runs inside the network-disabled image."""

import argparse
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def check(base, expected_commit, *, concurrent=False):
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
            return error.code, json.loads(error.read())

    for path in ("/", "/about", "/healthz", "/readyz", "/static/main.css", "/static/scripts.js"):
        status, content = request(path)
        assert status == 200 and content, (path, status)
    _, identity = request("/version")
    assert identity["website_commit"] == expected_commit, identity
    assert identity["engine_version"] == "0.3.0", identity
    assert request("/api/move", {"game": "chess", "moves": ["e2e5"]})[0] == 400
    samples = []
    for game in ("chess", "checkers", "chess"):
        _, initial = request("/api/position", {"game": game, "moves": []})
        moves = [initial["legal_moves"][0]["name"]]
        _, before = request("/api/position", {"game": game, "moves": moves})
        started = time.monotonic()
        status, result = request("/api/move", {"game": game, "moves": moves})
        elapsed = round((time.monotonic() - started) * 1000, 2)
        assert status == 200, (status, result)
        assert result["moves"][-1] in {move["name"] for move in before["legal_moves"]}
        assert result["turn"] == "white" and result["search"]["tree_branch_limit"] == 500
        samples.append({"game": game, "http_ms": elapsed, **result["search"]})
    statuses = []
    if concurrent:
        # A single local instance must refuse simultaneous searches, then recover.
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(request, "/api/move", {"game": "chess", "moves": ["e2e4"]})
                for _ in range(2)
            ]
            statuses = sorted(future.result()[0] for future in futures)
        assert statuses == [200, 429], statuses
        assert request("/healthz")[0] == 200
    return {"identity": identity, "samples": samples, "concurrent_statuses": statuses}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("commit")
    parser.add_argument("--concurrent", action="store_true")
    args = parser.parse_args()
    print(json.dumps(check(args.url, args.commit, concurrent=args.concurrent), indent=2))
