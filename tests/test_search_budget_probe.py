"""Matrix contract failures stop before a misleading qualification receipt."""

import pytest

from scripts.check_search_budgets import check, verify_origins


@pytest.mark.parametrize("fault", [None, "illegal", "recycled", "cpu", "identity", "refusal"])
def test_fixed_pair_checks_identity_legality_lifecycle_and_refusals(fault):
    calls = []
    identity = {
        "website_commit": "wrong" if fault == "identity" else "candidate",
        "engine_version": "0.3.0",
    }
    before = {
        "turn": "black",
        "outcome": None,
        "moves": ["e2e4"],
        "pieces": {"a1": "wr"},
        "legal_moves": [{"name": "e7e5"}],
    }

    def request(path, data=None):
        if path == "/version":
            return 200, identity
        if path == "/api/position":
            return 200, before
        if data["search_budget"] != 1000 or data["game"] != "chess" or not data["moves"]:
            return (200 if fault == "refusal" else 400), {}
        calls.append(data)
        return 200, {
            "moves": ["e2e4", "bad" if fault == "illegal" else "e7e5"],
            "turn": "white",
            "search": {
                "tree_branch_limit": 1000,
                "request_ms": 10,
                "cpu_ms": 14000 if fault == "cpu" else 5,
                "worker_peak_rss_bytes": 1024,
                "imports_ms": 1 if len(calls) == 1 or fault == "recycled" else 0,
            },
        }

    args = (
        "http://127.0.0.1:8080",
        "candidate",
        {"name": "fixture", "moves": ["e2e4"], "piece_count": 1},
        1000,
    )
    if fault:
        with pytest.raises(AssertionError):
            check(*args, request=request)
    else:
        result = check(*args, request=request)
        assert len(result["samples"]) == len(calls) == 2
    assert len(calls) <= 2


def test_matrix_refuses_public_execution():
    with pytest.raises(AssertionError, match="loopback"):
        check("https://production.run.app", "candidate", {"moves": ["e2e4"]}, 1000)


@pytest.mark.parametrize("fault", [None, "website", "engine", "source"])
def test_image_origin_contract_distinguishes_image_from_installed_wheel(fault):
    origins = {
        "flaskapp": "/app/flaskapp/__init__.py",
        "chipiron": "/runtime/site-packages/chipiron/__init__.py",
    }
    build = {"website_commit": "candidate"}
    if fault == "website":
        origins["flaskapp"] = "/runtime/site-packages/flaskapp/__init__.py"
    elif fault == "engine":
        origins["chipiron"] = "/source/chipiron/__init__.py"
    elif fault == "source":
        build["website_commit"] = "other"
    if fault:
        with pytest.raises(AssertionError):
            verify_origins(origins, "/runtime/site-packages", build, "candidate")
    else:
        verify_origins(origins, "/runtime/site-packages", build, "candidate")
