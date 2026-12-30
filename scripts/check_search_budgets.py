"""One fixed fresh/warm pair inside an existing network-disabled candidate image."""

import hashlib
import json
import sys
import sysconfig
import time
import urllib.error
import urllib.request
from importlib.metadata import distributions, version
from pathlib import Path
from urllib.parse import urlsplit


def verify_origins(origins, purelib, build, commit):
    # Dockerfile.web copies the website into /app and installs released dependencies.
    # The independent installed-wheel gate intentionally checks a different layout.
    assert origins["flaskapp"] == "/app/flaskapp/__init__.py", origins
    assert Path(origins["chipiron"]) == Path(purelib) / "chipiron/__init__.py", origins
    assert build == {"website_commit": commit}, build


def check(base, commit, history, budget, request=None):
    assert urlsplit(base).hostname == "127.0.0.1", "Qualification is loopback-only"
    assert budget in (500, 1000) and history["moves"]
    if request is None:

        def request(path, data=None):
            req = urllib.request.Request(
                base + path,
                data=None if data is None else json.dumps(data).encode(),
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=25) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                return error.code, json.load(error)

    code, identity = request("/version")
    assert code == 200 and identity["website_commit"] == commit
    assert identity["engine_version"] == "0.3.0"
    moves = history["moves"]
    code, before = request("/api/position", {"game": "chess", "moves": moves})
    assert code == 200 and before["turn"] == "black" and not before["outcome"]
    assert before["moves"] == moves and len(before["pieces"]) == history["piece_count"]
    legal = {move["name"] for move in before["legal_moves"]}
    samples = []
    for phase in ("fresh", "warm"):
        started = time.monotonic()
        code, result = request(
            "/api/move", {"game": "chess", "moves": moves, "search_budget": budget}
        )
        sample = {
            "phase": phase,
            "http_ms": (time.monotonic() - started) * 1000,
            "status": code,
            "response": result,
        }
        # A failed response remains in the hosted log even when no success receipt exists.
        print(json.dumps({"budget_sample": sample}), file=sys.stderr, flush=True)
        assert code == 200, sample
        search = result["search"]
        assert result["moves"][:-1] == moves and result["moves"][-1] in legal
        assert result["turn"] == "white" and search["tree_branch_limit"] == budget
        assert 0 <= search["request_ms"] < 20000
        assert 0 <= search["cpu_ms"] < 13000  # ceil(consumed CPU) + 12 seconds
        assert search["worker_peak_rss_bytes"] < 768 * 1024**2
        assert search["imports_ms"] > 0 if phase == "fresh" else search["imports_ms"] == 0
        samples.append(sample)
    # Refusals must leave the accepted state and identity intact; no extra search.
    for game, rejected_moves, rejected_budget in (
        ("chess", moves, 2000),
        ("chess", moves, 5000),
        ("chess", moves, 10000),
        ("checkers", [], 1000),
        ("chess", [], 1000),
        ("chess", moves, True),
    ):
        assert (
            request(
                "/api/move",
                {"game": game, "moves": rejected_moves, "search_budget": rejected_budget},
            )[0]
            == 400
        )
    assert request("/api/position", {"game": "chess", "moves": moves}) == (200, before)
    assert request("/version") == (200, identity)
    return {
        "history": history["name"],
        "budget": budget,
        "identity": identity,
        "samples": samples,
        "refusal_and_session_checks": "passed",
    }


if __name__ == "__main__":
    import chipiron

    import flaskapp
    from flaskapp.identity import verify_model

    origins = {
        package.__name__: str(Path(package.__file__).resolve()) for package in (flaskapp, chipiron)
    }
    build = json.loads(Path("/app/flaskapp/build-info.json").read_text())
    verify_origins(origins, sysconfig.get_path("purelib"), build, sys.argv[2])
    lock_hash = hashlib.sha256(Path("/app/requirements.lock").read_bytes()).hexdigest()
    assert lock_hash == sys.argv[5]
    pins = {name: version(name) for name in ("chipiron", "atomheart", "torch")}
    assert pins == {"chipiron": "0.3.0", "atomheart": "0.3.2", "torch": "2.16.0+cpu"}
    assert sys.version_info[:3] == (3, 14, 6)
    model = verify_model()
    installed = {dist.metadata["Name"]: dist.version for dist in distributions()}
    result = check(sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), int(sys.argv[4]))
    print(
        json.dumps(
            {
                **result,
                "package_origins": origins,
                "runtime_lock_sha256": lock_hash,
                "versions": pins,
                "installed_distributions": installed,
                "model_manifest_verified": model,
                "python": sys.version,
            }
        )
    )
