"""Offline editorial contracts, races and fault recovery; no cloud or engine execution."""

import base64
import io
import json
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from flaskapp.content_store import AmbiguousWrite, Conflict, GCSStore
from flaskapp.editorial import (
    Content,
    ContentCache,
    InvalidContent,
    ObjectVersion,
    canonical,
    normalize_video,
    sha256,
    validate,
)
from flaskapp.flask_app import create_app
from flaskapp.games import QUALIFIED_SEARCH_BUDGETS
from scripts import editorial, release
from scripts.editorial_store import LocalStore
from scripts.local_preview import create_preview

VIDEO = "_-OYOEZ-cIw"
OTHER = "abcdefghijk"  # Deliberately only an inert local fixture, not an approved film.
COPY = 'Un café, « Bonjour » et "hello".\nChoose a local game.'


@pytest.fixture
def store(tmp_path):
    result = LocalStore(tmp_path / "content.db")
    result.put(replace(Content(), video=VIDEO).raw, 0)
    return result


def plan_for(store, **kwargs):
    return editorial.preview(store, editorial.LOCAL_TARGET, **kwargs)


def apply(store, plan, **kwargs):
    raw = canonical(plan)
    return editorial.publish(
        store,
        raw,
        sha256(raw),
        lambda: editorial.LOCAL_TARGET,
        lambda written: {"local": written.generation},
        approved=True,
        **kwargs,
    )


@pytest.mark.parametrize(
    "value",
    [
        "<script>alert(1)</script>",
        "{{ config }}",
        "{% include 'x' %}",
        "a { color: red }",
        "https://evil.invalid",
        "www.example.org",
        "javascript:alert(1)",
        "data:text/html,test",
        "@import 'x';",
        "\x00",
        "\t",
        "",
        "x" * 1501,
        42,
        None,
        ["text"],
        "\ud800",
    ],
)
def test_reject_structural_or_invalid_copy(value):
    document = Content().document()
    document["fields"]["learn.intro"] = value
    raw = json.dumps(document).encode()
    with pytest.raises(InvalidContent):
        validate(raw)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d.update(schema_version=True),
        lambda d: d.update(schema_version=2),
        lambda d: d.update(extra="no"),
        lambda d: d["fields"].update(search_budget=1000),
        lambda d: d["fields"].update(price="1"),
        lambda d: d["fields"].update(model_claim="strongest"),
        lambda d: d["fields"].update({"encore.youtube_id": "https://youtu.be/" + VIDEO}),
        lambda d: d["fields"].update({"encore.youtube_id": ""}),
        lambda d: d["fields"].pop("encore.youtube_id"),
        lambda d: d.update(publication_id="unknown"),
    ],
)
def test_strict_versioned_schema(mutation):
    document = Content().document()
    mutation(document)
    with pytest.raises(InvalidContent):
        validate(canonical(document))


@pytest.mark.parametrize(
    "raw",
    [
        b'{"schema_version":1,"schema_version":1}',
        b"[]",
        b"\xff",
        b"x" * 8193,
        b'{"fields":{"learn.intro":"one","learn.intro":"two"}}',
    ],
)
def test_duplicate_malformed_and_oversize(raw):
    with pytest.raises(InvalidContent):
        validate(raw)


@pytest.mark.parametrize(
    "value", [VIDEO, "https://youtu.be/" + VIDEO, "https://www.youtube.com/watch?v=" + VIDEO]
)
def test_normalization_is_local_and_preserves_id(value):
    assert normalize_video(value) == VIDEO


@pytest.mark.parametrize(
    "value",
    [
        "https://evil.invalid/" + VIDEO,
        "https://youtube.com.evil.invalid/watch?v=" + VIDEO,
        "https://www.youtube.com/watch?v=" + VIDEO + "&v=" + OTHER,
        "https://youtu.be/" + VIDEO + "?t=180",
        "http://youtu.be/" + VIDEO,
        "https://a@youtu.be/" + VIDEO,
        "https://youtu.be:443/" + VIDEO,
        "https://youtu.be/" + VIDEO + "#x",
        "",
        None,
    ],
)
def test_unsupported_video_links_rejected(value):
    with pytest.raises(ValueError):
        normalize_video(value)


def test_rendered_snapshot_escape_multiline_csp_and_same_search_settings(store):
    apply(store, plan_for(store, field="learn.intro", text=COPY))
    apply(store, plan_for(store, video=OTHER))
    cache = ContentCache(store)
    app = create_app({"CONTENT_CACHE": cache, "CONTENT_GCS_BUCKET": "", "ENCORE_YOUTUBE_ID": VIDEO})
    client = app.test_client()
    about = client.get("/about")
    assert "Un café, « Bonjour » et &#34;hello&#34;.\nChoose a local game." in about.text
    ecosystem = client.get("/ecosystem")
    assert f'data-video="{OTHER}"' in ecosystem.text
    assert f"https://www.youtube.com/watch?v={OTHER}" in ecosystem.text
    assert "<iframe" not in ecosystem.text
    assert (
        "frame-src https://www.youtube-nocookie.com" in ecosystem.headers["Content-Security-Policy"]
    )
    assert "frame-ancestors 'none'" in ecosystem.headers["Content-Security-Policy"]
    assert about.headers["X-Content-Generation"] == ecosystem.headers["X-Content-Generation"] == "3"
    assert about.headers["X-Content-SHA256"] == ecosystem.headers["X-Content-SHA256"]
    assert "frame-src" not in about.headers["Content-Security-Policy"]
    assert QUALIFIED_SEARCH_BUDGETS == {"chess": (500, 1000), "checkers": (500,)}


def test_only_editable_pages_read_one_snapshot_and_no_startup_or_health_reads(store):
    calls = []

    def get():
        calls.append(True)
        return store.get()

    app = create_app(
        {"CONTENT_CACHE": ContentCache(SimpleNamespace(get=get)), "CONTENT_GCS_BUCKET": ""}
    )
    client = app.test_client()
    for path in ("/", "/healthz", "/readyz", "/version", "/morpion", "/static/encore.js"):
        assert client.get(path).status_code == 200
    assert client.post("/api/move", json={"game": "invalid"}).status_code == 400
    assert not calls
    assert client.get("/ecosystem").status_code == 200
    assert client.get("/about").status_code == 200
    assert len(calls) == 1


def test_warm_cold_disable_invalid_and_multi_instance_convergence(store):
    now = [1.0]
    caches = [ContentCache(store, clock=lambda: now[0]) for _ in range(2)]
    assert [cache.get().content.video for cache in caches] == [VIDEO, VIDEO]
    apply(store, plan_for(store, disable=True))
    assert caches[0].get().content.video == VIDEO  # Explicit bounded propagation window.
    now[0] += 13
    assert [cache.get().content.video for cache in caches] == [None, None]
    store.put(b'{"schema_version":2}', 2)
    now[0] += 13
    assert caches[0].get().state == "stale-invalid-film-disabled"
    assert caches[0].get().content.video is None
    cold = ContentCache(store)
    app = create_app({"CONTENT_CACHE": cold, "CONTENT_GCS_BUCKET": "", "ENCORE_YOUTUBE_ID": VIDEO})
    response = app.test_client().get("/ecosystem")
    assert "cold-invalid-film-disabled" == response.headers["X-Content-State"]
    assert (
        "youtube" not in response.text
        and "frame-src" not in response.headers["Content-Security-Policy"]
    )


def test_unavailable_store_keeps_validated_text_but_expires_film(store):
    now = [1.0]
    fail = [False]

    def get():
        if fail[0]:
            raise TimeoutError("offline")
        return store.get()

    apply(store, plan_for(store, field="learn.intro", text=COPY))
    cache = ContentCache(SimpleNamespace(get=get), clock=lambda: now[0])
    assert cache.get().content.video == VIDEO
    fail[0] = True
    now[0] += 13
    result = cache.get()
    assert result.content.learn == COPY and result.content.video is None
    assert result.state == "stale-unavailable-film-disabled"


def test_coalescing_bounded_wait_and_late_result_never_revives_film():
    entered, finish = threading.Event(), threading.Event()
    calls = []

    def get():
        calls.append(True)
        entered.set()
        assert finish.wait(2)
        return ObjectVersion(1, replace(Content(), video=VIDEO).raw)

    cache = ContentCache(SimpleNamespace(get=get), wait_seconds=0.03)
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: cache.get(), range(16)))
    assert entered.is_set() and len(calls) == 1
    assert time.monotonic() - started < 0.5
    assert all(result.content.video is None for result in results)
    finish.set()
    # Join the one worker through its observable completion, not repeated model polling.
    deadline = time.monotonic() + 1
    while cache._reading and time.monotonic() < deadline:
        time.sleep(0.001)
    assert cache.get().state == "cold-timeout-film-disabled"
    assert len(calls) == 1


def test_generation_compare_and_swap_across_store_instances(store):
    def write(index):
        try:
            return (
                LocalStore(store.path).put(replace(Content(), learn=str(index)).raw, 1).generation
            )
        except Conflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, (1, 2)))
    assert results.count(2) == results.count("conflict") == 1
    assert store.get(1).raw == replace(Content(), video=VIDEO).raw
    with pytest.raises(Conflict):
        store.put(Content().raw, 0)


def test_review_staleness_expiry_exact_hash_and_approval(store):
    plan = plan_for(store, field="learn.intro", text=COPY)
    raw = canonical(plan)
    with pytest.raises(ValueError, match="hash"):
        editorial.checked_review(raw, "0" * 64)
    with pytest.raises(ValueError, match="expired"):
        editorial.checked_review(raw, sha256(raw), now=plan["expires_at"] + 1)
    with pytest.raises(ValueError, match="review is required"):
        editorial.publish(store, raw, sha256(raw), lambda: editorial.LOCAL_TARGET, lambda v: {})
    apply(store, plan)
    with pytest.raises(Conflict):
        apply(store, plan)
    assert store.get().generation == 2


def test_restore_is_new_conditional_write_and_cannot_overwrite_newer_editor(store):
    apply(store, plan_for(store, disable=True))
    restore = plan_for(store, restore=1)
    apply(store, plan_for(store, field="ecosystem.intro", text="Discover the projects."))
    with pytest.raises(Conflict):
        apply(store, restore)
    receipt = apply(store, plan_for(store, restore=2))
    assert receipt["new_generation"] == 4
    assert validate(store.get().raw).video is None
    assert validate(store.get(1).raw).video == VIDEO


@pytest.mark.parametrize("landed", [True, False])
def test_ambiguous_write_reconciles_exact_nonce_hash_and_never_retries(store, landed):
    plan = plan_for(store, disable=True)
    writes = []

    def put(raw, expected):
        writes.append(True)
        if landed:
            store.put(raw, expected)
        raise AmbiguousWrite("response lost")

    wrapper = SimpleNamespace(get=store.get, put=put)
    receipts = []
    if landed:
        receipt = apply(wrapper, plan, journal=lambda r: receipts.append(dict(r)))
        assert receipt["resolved_ambiguous_write"] and receipt["status"] == "verified"
    else:
        with pytest.raises(ValueError, match="unresolved"):
            apply(wrapper, plan, journal=lambda r: receipts.append(dict(r)))
        assert receipts[-1]["status"] == "ambiguous"
    assert len(writes) == 1 and receipts[0]["status"] == "write-attempted"


def test_revision_change_incompatible_app_and_post_write_verification_failure(store):
    plan = plan_for(store, disable=True)
    raw = canonical(plan)
    with pytest.raises(ValueError, match="changed"):
        editorial.publish(
            store,
            raw,
            sha256(raw),
            lambda: editorial.LOCAL_TARGET | {"revision": "other"},
            lambda v: {},
            approved=True,
        )
    with pytest.raises(ValueError, match="schema"):
        editorial.preview(store, editorial.LOCAL_TARGET | {"schema": 0}, disable=True)
    receipts = []

    def fail(_):
        raise ValueError("unavailable film / public verification failed")

    with pytest.raises(ValueError, match="unavailable"):
        editorial.publish(
            store,
            raw,
            sha256(raw),
            lambda: editorial.LOCAL_TARGET,
            fail,
            approved=True,
            journal=lambda r: receipts.append(dict(r)),
        )
    assert receipts[-1]["status"] == "written-unverified" and store.get().generation == 2


def test_compatible_app_rollback_keeps_content_and_legacy_rollback_is_refused(store, monkeypatch):
    apply(store, plan_for(store, disable=True))
    for old_env in (VIDEO, OTHER):
        app = create_app(
            {
                "CONTENT_CACHE": ContentCache(store),
                "CONTENT_GCS_BUCKET": "",
                "ENCORE_YOUTUBE_ID": old_env,
            }
        )
        assert "youtube" not in app.test_client().get("/ecosystem").text
    monkeypatch.setenv("WEBSITE_EDITORIAL_BUCKET", "approved-bucket")
    with pytest.raises(ValueError, match="legacy rollback"):
        release.require_editorial_identity({"revision": "old-env-only"})
    release.require_editorial_identity(
        {"editorial_schema": 1, "editorial_source": sha256(b"approved-bucket")}
    )
    with pytest.raises(ValueError, match="legacy rollback"):
        release.restore({"baseline": {"revision": "chipiron-old", "digest": "old", "identity": {}}})


def test_local_preview_ignores_cloud_and_can_read_local_store(store, monkeypatch):
    monkeypatch.setenv("CONTENT_GCS_BUCKET", "must-never-be-contacted")
    app = create_preview(content_store=store.path)
    assert app.test_client().get("/ecosystem").headers["X-Content-Generation"] == "1"
    assert app.test_client().get("/version").json["editorial_source"] == "local"


def test_cloud_transport_conditional_write_and_version_headers():
    store = GCSStore("approved-bucket", token="fixture-token")
    calls = []

    def open_request(request, timeout):
        calls.append((request, timeout))
        response = io.BytesIO(
            Content().raw if request.get_method() == "GET" else b'{"generation":"12"}'
        )
        response.headers = {"x-goog-generation": "12"}
        return response

    store.opener = SimpleNamespace(open=open_request)
    assert store.get(12).generation == 12
    assert store.put(Content().raw, 11).generation == 12
    assert calls[0][0].full_url.endswith("/current.json?generation=12")
    assert "ifGenerationMatch=11" in calls[1][0].full_url
    assert calls[1][0].data == Content().raw
    assert [timeout for _, timeout in calls] == [0.4, 5]

    def conflict(*_args, **_kwargs):
        raise urllib.error.HTTPError("fixture", 412, "conflict", {}, None)

    store.opener = SimpleNamespace(open=conflict)
    with pytest.raises(Conflict):
        store.put(Content().raw, 11)


@pytest.mark.parametrize("timeout", [0, -1, 5.1, float("nan"), float("inf")])
def test_object_read_budget_is_bounded(timeout):
    with pytest.raises(ValueError, match="at most five seconds"):
        GCSStore("approved-bucket", read_timeout=timeout)


def test_publisher_read_budget_preserves_metadata_timeout():
    store = GCSStore("approved-bucket", read_timeout=editorial.PUBLISHER_READ_TIMEOUT)
    calls = []

    def open_request(request, timeout):
        calls.append(timeout)
        metadata = request.full_url.startswith("http://metadata.google.internal/")
        response = io.BytesIO(
            b'{"access_token":"fixture-token","expires_in":3600}' if metadata else Content().raw
        )
        response.headers = {"x-goog-generation": "12"}
        return response

    store.opener = SimpleNamespace(open=open_request)
    assert store.get().generation == 12
    assert calls == [0.4, 5]


@pytest.mark.parametrize(
    ("read_latency", "lost_write_response", "status"),
    [
        (1.2, False, "verified"),
        (5.1, False, "written-unverified"),
        (1.2, True, "verified"),
        (5.1, True, "ambiguous"),
    ],
)
def test_cloud_restore_readback_budget_and_single_write(
    store, monkeypatch, tmp_path, read_latency, lost_write_response, status
):
    # Model transport latency against its supplied socket deadline, without sleeping.
    apply(store, plan_for(store, field="learn.intro", text="A local copy correction."))
    plan = plan_for(store, restore=1)
    raw = canonical(plan)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "work").mkdir()
    receipt_path = tmp_path / "work/editorial-receipt.json"
    for key, value in {
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REF_PROTECTED": "true",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_ACTOR": "fixture-reviewer",
        "GITHUB_RUN_ID": "123",
        "GITHUB_RUN_ATTEMPT": "1",
        "WEBSITE_EDITORIAL_ENABLED": "true",
        "EDITORIAL_OPERATION": "restore",
        "EDITORIAL_REVIEW": base64.b64encode(raw).decode(),
        "EDITORIAL_REVIEW_HASH": sha256(raw),
        "EDITORIAL_POLICY_REVIEWED": "true",
        "CONTENT_BUCKET": "approved-bucket",
        "CLOUDSDK_AUTH_ACCESS_TOKEN": "fixture-token",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(editorial, "cloud_target", lambda _: editorial.LOCAL_TARGET)
    verified = []
    monkeypatch.setattr(editorial, "verify_public", lambda written: verified.append(written))
    writes, read_timeouts = [], []

    def open_request(request, timeout):
        query = parse_qs(urlsplit(request.full_url).query)
        if request.get_method() == "POST":
            assert timeout == 5
            intent = json.loads(receipt_path.read_text())
            assert intent["status"] == "write-attempted"
            assert intent["new_sha256"] == sha256(request.data)
            writes.append(request)
            version = store.put(request.data, int(query["ifGenerationMatch"][0]))
            if lost_write_response:
                raise TimeoutError("fixture write response lost after landing")
            return io.BytesIO(json.dumps({"generation": version.generation}).encode())
        read_timeouts.append(timeout)
        if writes and read_latency > timeout:
            raise TimeoutError("fixture read deadline exceeded")
        generation = int(query["generation"][0]) if "generation" in query else None
        version = store.get(generation)
        response = io.BytesIO(version.raw)
        response.headers = {"x-goog-generation": str(version.generation)}
        return response

    monkeypatch.setattr(
        "urllib.request.build_opener", lambda *_: SimpleNamespace(open=open_request)
    )
    if status == "verified":
        editorial.workflow()
    else:
        with pytest.raises(TimeoutError, match="read deadline exceeded"):
            editorial.workflow()
    receipt = json.loads(receipt_path.read_text())
    assert receipt["status"] == status and len(writes) == 1
    assert read_timeouts and set(read_timeouts) == {5}
    assert store.get().generation == 3
    assert validate(store.get().raw).document()["fields"] == plan["candidate"]["fields"]
    assert validate(store.get().raw).video == VIDEO
    assert bool(verified) == (status == "verified")
    if status == "written-unverified":
        assert receipt["new_generation"] == 3 and receipt["error"]
    if status == "ambiguous":
        assert "new_generation" not in receipt and receipt["error"]
    if status == "verified" and lost_write_response:
        assert receipt["resolved_ambiguous_write"] is True


def test_cloud_review_uses_publisher_read_budget(store, monkeypatch, tmp_path):
    calls = []

    def cloud_store(bucket, **kwargs):
        calls.append((bucket, kwargs))
        return store

    monkeypatch.setattr(editorial, "GCSStore", cloud_store)
    monkeypatch.setattr(editorial, "cloud_target", lambda _: editorial.LOCAL_TARGET)
    monkeypatch.setenv("CLOUDSDK_AUTH_ACCESS_TOKEN", "fixture-token")
    monkeypatch.setattr(
        "sys.argv",
        [
            "editorial",
            "preview",
            "--bucket",
            "approved-bucket",
            "--restore",
            "1",
            "--out",
            str(tmp_path / "review.json"),
        ],
    )
    apply(store, plan_for(store, field="learn.intro", text="A local copy correction."))
    editorial.main()
    assert calls == [("approved-bucket", {"token": "fixture-token", "read_timeout": 5})]


def test_workflow_uses_same_lock_and_typed_environment_inputs():
    content = yaml.safe_load(Path(".github/workflows/editorial.yml").read_text())
    app = yaml.safe_load(Path(".github/workflows/release.yml").read_text())
    assert content["concurrency"] == app["concurrency"]
    job = content["jobs"]["editorial"]
    assert "github.ref_protected" in job["if"] and "WEBSITE_EDITORIAL_ENABLED" in job["if"]
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    for step in job["steps"]:
        if "run" in step:
            assert "${{" not in step["run"] and "pip " not in step["run"]
    assert "tests/test_editorial.py" in Path(".github/workflows/ci.yaml").read_text()


def test_semantic_review_is_explicit_policy_not_a_fictional_classifier(store):
    # Syntax cannot establish truth. Only approved editorial prose may be published.
    plan = plan_for(store, field="learn.intro", text="This engine wins every game.")
    assert plan["policy"] == "editorial-copy-v1"
    raw = canonical(plan)
    with pytest.raises(ValueError, match="review is required"):
        editorial.publish(store, raw, sha256(raw), lambda: editorial.LOCAL_TARGET, lambda v: {})


def test_ambiguous_write_superseded_by_another_editor_is_not_retried(store):
    plan = plan_for(store, disable=True)
    writes = []

    def put(raw, expected):
        writes.append(True)
        first = store.put(raw, expected)
        store.put(replace(Content(), learn="A newer approved correction.").raw, first.generation)
        raise AmbiguousWrite("response lost while another editor published")

    with pytest.raises(ValueError, match="superseded"):
        apply(SimpleNamespace(get=store.get, put=put), plan)
    assert len(writes) == 1 and store.get().generation == 3


def test_mutated_restore_and_incompatible_historical_version_refused(store):
    apply(store, plan_for(store, disable=True))
    plan = plan_for(store, restore=1)
    plan["candidate"]["fields"]["learn.intro"] = "Not the selected historical copy."
    with pytest.raises(ValueError, match="retained version"):
        apply(store, plan)
    store.put(b'{"schema_version":2}', 2)
    with pytest.raises(InvalidContent, match="keys"):
        plan_for(store, restore=1)


def test_workflow_guard_retains_rejected_input_without_cloud_access(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "work").mkdir()
    monkeypatch.setenv("GITHUB_REF", "refs/heads/unapproved")
    monkeypatch.setenv("EDITORIAL_REVIEW", "fixture-review")
    with pytest.raises(ValueError, match="Protected manual"):
        editorial.workflow()
    receipt = json.loads((tmp_path / "work/editorial-receipt.json").read_text())
    assert receipt["status"] == "preflight-rejected"
    assert receipt["review_input_base64"] == "fixture-review"


def test_http_headers_and_markup_use_exactly_one_snapshot():
    from flaskapp.editorial import Snapshot

    calls = []

    def get():
        calls.append(True)
        return Snapshot(
            replace(Content(), video=VIDEO if len(calls) == 1 else None), len(calls), "fresh"
        )

    app = create_app({"CONTENT_CACHE": SimpleNamespace(get=get), "CONTENT_GCS_BUCKET": ""})
    response = app.test_client().get("/ecosystem")
    assert len(calls) == 1 and response.headers["X-Content-Generation"] == "1"
    assert VIDEO in response.text and "frame-src" in response.headers["Content-Security-Policy"]
