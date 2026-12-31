"""Probe expectations use recorded release identity and allow bounded cloud concurrency."""

import io
import json
import urllib.error

import pytest

from scripts import check_service, monitor_release


def http_fixture(
    monkeypatch, *, illegal=False, missing_asset=None, disjoint=True, search_art=True, encore=False
):
    class Response(io.BytesIO):
        status = 200

    def request(req, timeout):
        path = req.full_url.removeprefix("https://fixture.run.app")
        body = json.loads(req.data) if req.data else {}
        if path == missing_asset:
            raise urllib.error.HTTPError(
                req.full_url, 404, "missing asset", {}, io.BytesIO(b"<html>Not Found</html>")
            )
        if path in ("/healthz", "/readyz"):
            raise urllib.error.HTTPError(req.full_url, 404, "reserved edge path", {}, io.BytesIO())
        if path == "/ecosystem" and encore:
            return Response(b'<img src="/static/family/illustrations/encore-family.webp">')
        if path == "/about" and search_art:
            return Response(b'<img src="/static/family/illustrations/chipiron-search.webp">')
        if path == "/version":
            value = {"website_commit": "fixture", "engine_version": "0.4.0"}
        elif path == "/api/position":
            value = {"legal_moves": [{"name": "e7e5" if body["moves"] else "e2e4"}]}
        elif path == "/api/morpion/position":
            if body.get("variant") == "5D" and not disjoint:
                raise urllib.error.HTTPError(
                    req.full_url, 400, "unsupported", {}, io.BytesIO(b"{}")
                )
            value = {
                "variant": body.get("variant", "5T"),
                "legal_count": 28,
                "points": [0] * (36 + len(body["moves"])),
                "legal_moves": [{"action": [0, 0, 3, 0]}],
            }
        elif path == "/api/move" and body["moves"] == ["e2e5"]:
            raise urllib.error.HTTPError(req.full_url, 400, "invalid", {}, io.BytesIO(b"{}"))
        elif path == "/api/move":
            value = {
                "moves": ["e2e4", "illegal" if illegal else "e7e5"],
                "turn": "white",
                "search": {"tree_branch_limit": 500},
            }
        else:
            return Response(b"asset")
        if path == "/api/move" and body.get("include_evidence"):
            value["search"]["evidence"] = {
                "schema_version": 1,
                "source": "released_recommendation",
                "game": body["game"],
                "moves": body["moves"],
                "perspective": "white",
                "candidates": [
                    {
                        "move": "e7e5",
                        "selected": True,
                        "value": {"score": 0.1, "certainty": "estimate"},
                    }
                ],
            }
        return Response(json.dumps(value).encode())

    monkeypatch.setattr(check_service.urllib.request, "urlopen", request)


def test_cloud_probe_accepts_two_legal_replies_and_recorded_engine_version(monkeypatch):
    http_fixture(monkeypatch)
    result = check_service.check(
        "https://fixture.run.app", "fixture", cloud_concurrent=True, engine_version="0.4.0"
    )
    assert result["concurrent_statuses"] == [200, 200]
    assert [sample["game"] for sample in result["samples"]] == ["chess", "checkers", "chess"]


def test_local_instance_still_requires_busy_refusal(monkeypatch):
    http_fixture(monkeypatch)
    with pytest.raises(AssertionError):
        check_service.check("https://fixture.run.app", "fixture", concurrent=True)


@pytest.mark.parametrize("illegal", [False, True])
def test_probe_refuses_wrong_version_or_illegal_move(monkeypatch, illegal):
    http_fixture(monkeypatch, illegal=illegal)
    with pytest.raises(AssertionError):
        check_service.check(
            "https://fixture.run.app", "fixture", engine_version="0.4.0" if illegal else "0.3.0"
        )


def test_monitor_uses_restored_identity_not_candidate(monkeypatch, tmp_path):
    old = {"website_commit": "old"}
    receipt = {
        "run_id": 4,
        "workflow_commit": "workflow",
        "status": "passed",
        "operation": "rollback",
        "baseline": {"identity": old, "revision": "chipiron-old"},
        "identity": {"website_commit": "new"},
    }
    monkeypatch.setattr(monitor_release, "release_records", lambda _: iter([({"id": 9}, receipt)]))
    monkeypatch.setattr(monitor_release, "api", lambda _: [{"state": "success"}])
    monkeypatch.setattr(
        monitor_release, "trusted_run", lambda *_: {"id": 4, "head_sha": "workflow"}
    )
    calls = []
    monkeypatch.setattr(
        monitor_release, "probe", lambda *args: calls.append(args) or {"status": "passed"}
    )
    assert monitor_release.monitor(tmp_path)["release_run"] == 4
    assert calls == [(monitor_release.PUBLIC_URL, old, "chipiron-old")]
    del receipt["baseline"]["identity"]
    with pytest.raises(ValueError, match="Legacy rollback"):
        monitor_release.monitor(tmp_path)


def test_evidence_qualification_is_explicit_and_preserves_old_production_probe(monkeypatch):
    http_fixture(monkeypatch)
    observed = check_service.check("https://fixture.run.app", "fixture", evidence=True)
    assert all(sample["evidence"]["perspective"] == "white" for sample in observed["samples"])
    ordinary = check_service.check("https://fixture.run.app", "fixture")
    assert all("evidence" not in sample for sample in ordinary["samples"])


def test_disjoint_gate_requires_new_rules_but_5t_rollback_keeps_original_contract(monkeypatch):
    http_fixture(monkeypatch)
    assert check_service.check("https://fixture.run.app", "fixture", morpion_5d=True)["samples"]
    http_fixture(monkeypatch, disjoint=False)
    with pytest.raises(AssertionError):
        check_service.check("https://fixture.run.app", "fixture", morpion_5d=True)
    assert check_service.check("https://fixture.run.app", "fixture", morpion=True)["samples"]


@pytest.mark.parametrize(
    "missing_asset",
    [
        "/static/family/brand/wordmark.svg",
        "/static/family/illustrations/chipiron-search.webp",
        "/static/family/pieces/bn.svg",
        "/static/family/fonts/Manrope_700Bold.ttf",
    ],
)
def test_container_requires_family_assets_without_breaking_legacy_rollback(
    monkeypatch, missing_asset
):
    http_fixture(monkeypatch, missing_asset=missing_asset)
    with pytest.raises(AssertionError, match=missing_asset):
        check_service.check("https://fixture.run.app", "fixture", family_assets=True)
    assert check_service.check("https://fixture.run.app", "fixture")["samples"]


def test_family_rollback_before_search_illustration_keeps_original_assets(monkeypatch):
    http_fixture(
        monkeypatch,
        search_art=False,
        missing_asset="/static/family/illustrations/chipiron-search.webp",
    )
    assert check_service.check("https://fixture.run.app", "fixture", family_assets=True)["samples"]


@pytest.mark.parametrize(
    "asset",
    [
        "encore.css",
        "encore.js",
        "family/illustrations/encore-family.webp",
        "family/illustrations/encore-poster.webp",
    ],
)
def test_encore_assets_required_when_photo_is_served(monkeypatch, asset):
    http_fixture(monkeypatch, encore=True, missing_asset="/static/" + asset)
    with pytest.raises(AssertionError):
        check_service.check(
            "https://fixture.run.app", "fixture", family_assets=True, engine_version="0.4.0"
        )


def test_legacy_rollback_does_not_require_encore_assets(monkeypatch):
    http_fixture(monkeypatch, encore=False, missing_asset="/static/encore.css")
    check_service.check(
        "https://fixture.run.app", "fixture", family_assets=True, engine_version="0.4.0"
    )
