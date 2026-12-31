"""Exercise release trust and recovery boundaries without external commands or services."""

import copy
import fnmatch
import hashlib
import io
import json
import stat
import subprocess
import warnings
import zipfile
from pathlib import Path

import pytest
import yaml

from scripts import release
from scripts import release_evidence as evidence
from scripts.release import cloud as cloud_command

COMMIT = "a" * 40
PREVIOUS_COMMIT = "b" * 40
BASELINE = "chipiron-baseline"
CANDIDATE = "chipiron-w-10-20-1"
FOREIGN = "chipiron-other-owner"
OLD_IMAGE = release.REGISTRY + "@sha256:" + "1" * 64
NEW_IMAGE = release.REGISTRY + "@sha256:" + "2" * 64
PREVIEW_URL = "https://w-preview---chipiron.example.run.app"
RUNTIME_ACCOUNT = "website-runtime@chipironchess.iam.gserviceaccount.com"


@pytest.fixture(autouse=True)
def forbid_external_operations(monkeypatch, tmp_path):
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(tmp_path / "timings.jsonl"))

    def forbidden(*_args, **_kwargs):
        pytest.fail("This regression must mock every external operation")

    for module, attribute in (
        (evidence, "command"),
        (evidence, "api"),
        (evidence, "post"),
        (evidence.subprocess, "run"),
        (release, "command"),
        (release, "cloud"),
        (release, "record_release"),
        (release, "probe"),
        (release, "legacy_probe"),
        (release.urllib.request, "urlopen"),
        (release.time, "sleep"),
    ):
        monkeypatch.setattr(module, attribute, forbidden)


def main_run():
    return {
        "id": 10,
        "run_attempt": 1,
        "repository": {"id": evidence.REPO_ID, "owner": {"id": evidence.OWNER_ID}},
        "head_repository": {"id": evidence.REPO_ID},
        "head_branch": "main",
        "head_sha": COMMIT,
        "path": ".github/workflows/ci.yaml",
        "event": "push",
        "status": "completed",
        "conclusion": "success",
    }


@pytest.mark.parametrize("failure", [None, "identity", "push"])
def test_image_publication_timings_preserve_identity_and_failure_gates(
    tmp_path, monkeypatch, failure
):
    image_id = "sha256:" + "3" * 64
    data = dict(image_id=image_id, website_commit=COMMIT, source_run=10, run_id=20, run_attempt=1)
    calls = []

    def command(*args, **_kwargs):
        calls.append(args)
        if args[:3] == ("docker", "image", "inspect"):
            return json.dumps(
                [
                    {
                        "Id": "wrong" if failure == "identity" else image_id,
                        "Config": {"Labels": {"org.opencontainers.image.revision": COMMIT}},
                    }
                ]
            )
        if args[:3] == ("docker", "image", "push") and failure == "push":
            raise RuntimeError("private registry failure")
        if args[:3] == ("docker", "buildx", "imagetools"):
            return json.dumps({"config": {"digest": image_id}})
        if args[:2] == ("gcloud", "artifacts"):
            return json.dumps({"image_summary": {"digest": "sha256:" + "2" * 64}})
        return ""

    monkeypatch.setattr(release, "command", command)
    if failure:
        with pytest.raises((ValueError, RuntimeError)):
            release.published_image(data, tmp_path)
    else:
        assert release.published_image(data, tmp_path) == NEW_IMAGE
    rows = [json.loads(line) for line in (tmp_path / "timings.jsonl").read_text().splitlines()]
    assert rows[0]["phase"] == "docker_load" and rows[0]["status"] == "passed"
    if failure == "identity":
        assert len(rows) == 1 and not any(args[:3] == ("docker", "image", "push") for args in calls)
    else:
        assert rows[1]["phase"] == "registry_push"
        assert rows[1]["status"] == ("failed" if failure else "passed")
    assert "private registry" not in (tmp_path / "timings.jsonl").read_text()


@pytest.mark.parametrize("operation", ["deploy", "services", "revisions"])
def test_cloud_image_import_wait_is_bounded_and_only_for_deploy(monkeypatch, operation):
    calls = []

    def command(*args, timeout):
        calls.append((args, timeout))
        if operation == "deploy" and timeout < 151:
            raise subprocess.TimeoutExpired(args, timeout)
        return '{"status":"ready"}'

    monkeypatch.setattr(release, "command", command)
    assert cloud_command(operation, release.SERVICE) == {"status": "ready"}
    assert len(calls) == 1
    assert calls[0][0][:3] == ("gcloud", "run", operation)
    assert calls[0][1] == (300 if operation == "deploy" else 120)


@pytest.mark.parametrize(
    ("field", "replacement", "message"),
    [
        ("repository", {"id": 99, "owner": {"id": evidence.OWNER_ID}}, "Wrong repository"),
        ("repository", {"id": evidence.REPO_ID, "owner": {"id": 99}}, "Wrong repository owner"),
        ("head_repository", {"id": 99}, "Foreign source repository"),
        ("head_branch", "feature", "Only main evidence"),
        ("event", "pull_request", "Wrong workflow or event"),
        ("event", "workflow_dispatch", "Wrong workflow or event"),
        ("path", ".github/workflows/other.yaml", "Wrong workflow or event"),
        ("status", "in_progress", "Run is not eligible"),
        ("conclusion", "failure", "Run is not eligible"),
        ("head_sha", "main", "Invalid source commit"),
    ],
)
def test_refuse_untrusted_main_run(field, replacement, message):
    run = main_run()
    run[field] = replacement
    with pytest.raises(ValueError, match=message):
        evidence.validate_run(run, ".github/workflows/ci.yaml", "push")


@pytest.mark.parametrize("comparison", ["ahead", "identical", "behind", "diverged"])
def test_selected_run_must_remain_on_main(monkeypatch, comparison):
    calls = []

    def api(path):
        calls.append(path)
        return main_run() if path == "actions/runs/10" else {"status": comparison}

    monkeypatch.setattr(evidence, "api", api)
    if comparison in ("ahead", "identical"):
        assert evidence.trusted_run("10", ".github/workflows/ci.yaml", "push") == main_run()
    else:
        with pytest.raises(ValueError, match="Source is no longer on main"):
            evidence.trusted_run("10", ".github/workflows/ci.yaml", "push")
    assert calls == ["actions/runs/10", f"compare/{COMMIT}...main"]


def test_failed_run_requires_explicit_recovery_mode():
    run = main_run()
    run.update(path=evidence.RELEASE_WORKFLOW, event="workflow_dispatch", conclusion="failure")
    with pytest.raises(ValueError, match="Run is not eligible"):
        evidence.validate_run(run, evidence.RELEASE_WORKFLOW, "workflow_dispatch")
    evidence.validate_run(run, evidence.RELEASE_WORKFLOW, "workflow_dispatch", recovery=True)
    run["status"] = "in_progress"
    with pytest.raises(ValueError, match="Run is not eligible"):
        evidence.validate_run(run, evidence.RELEASE_WORKFLOW, "workflow_dispatch", recovery=True)


def zip_bytes(entries):
    output = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(output, "w") as archive:
        warnings.simplefilter("ignore", UserWarning)
        for name, body in entries:
            archive.writestr(name, body)
    return output.getvalue()


def test_safe_artifact_extracts_only_expected_files_and_preserves_existing(tmp_path):
    archive = tmp_path / "artifact.zip"
    archive.write_bytes(zip_bytes([("release.json", b'{"status":"passed"}')]))
    destination = tmp_path / "release"
    evidence.extract_artifact(archive, destination, ["release.json"], ["release.json"], 1024)
    assert json.loads((destination / "release.json").read_text()) == {"status": "passed"}
    with pytest.raises(FileExistsError):
        evidence.extract_artifact(archive, destination, ["release.json"], ["release.json"], 1024)
    assert json.loads((destination / "release.json").read_text()) == {"status": "passed"}


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ("duplicate", "Duplicate artifact entries"),
        ("missing", "Artifact file set"),
        ("extra", "Artifact file set"),
        ("traversal", "Artifact path"),
        ("absolute", "Artifact path"),
        ("backslash", "Artifact path"),
        ("symlink", "Artifact contains a non-file"),
        ("oversized", "Oversized artifact"),
    ],
)
def test_reject_unsafe_artifacts_before_extraction(tmp_path, failure, message):
    entries = [("release.json", b"{}")]
    allowed = required = ["release.json"]
    if failure == "duplicate":
        entries *= 2
    elif failure == "missing":
        entries = []
    elif failure == "extra":
        entries.append(("surprise.json", b"{}"))
    elif failure in ("traversal", "absolute", "backslash"):
        name = {
            "traversal": "../release.json",
            "absolute": "/release.json",
            "backslash": "..\\release.json",
        }[failure]
        entries = [(name, b"{}")]
        allowed = required = [name]
    elif failure == "symlink":
        info = zipfile.ZipInfo("release.json")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        entries = [(info, b"target")]
    elif failure == "oversized":
        entries = [("release.json", b"x" * 1025)]
    archive = tmp_path / "artifact.zip"
    archive.write_bytes(zip_bytes(entries))
    destination = tmp_path / "release"
    with pytest.raises(ValueError, match=message):
        evidence.extract_artifact(archive, destination, allowed, required, 1024)
    assert not destination.exists()


@pytest.mark.parametrize("failure", [None, "expired", "foreign-source", "missing-hash", "bad-hash"])
def test_artifact_requires_bound_source_and_download_hash(tmp_path, monkeypatch, failure):
    contents = zip_bytes([("release.json", b"{}")])
    digest = "sha256:" + hashlib.sha256(contents).hexdigest()
    item = {
        "id": 7,
        "name": "release-10-1",
        "expired": False,
        "size_in_bytes": len(contents),
        "digest": digest,
        "workflow_run": {"head_sha": COMMIT},
    }
    if failure == "expired":
        item["expired"] = True
    elif failure == "foreign-source":
        item["workflow_run"]["head_sha"] = PREVIOUS_COMMIT
    elif failure == "missing-hash":
        del item["digest"]
    elif failure == "bad-hash":
        item["digest"] = "sha256:" + "0" * 64
    monkeypatch.setattr(evidence, "api", lambda _path: {"total_count": 1, "artifacts": [item]})
    downloads = []

    def download(args, *, stdout, **_kwargs):
        downloads.append(args)
        stdout.write(contents)

    monkeypatch.setattr(evidence.subprocess, "run", download)
    destination = tmp_path / "release"
    if failure:
        with pytest.raises(ValueError):
            evidence.artifact(
                main_run(), item["name"], destination, ["release.json"], ["release.json"], 1024
            )
        assert not destination.exists()
        assert len(downloads) == (1 if failure == "bad-hash" else 0)
    else:
        result = evidence.artifact(
            main_run(), item["name"], destination, ["release.json"], ["release.json"], 1024
        )
        assert result == {"id": 7, "name": item["name"], "digest": digest}
        assert (destination / "release.json").read_text() == "{}"
        assert len(downloads) == 1


def identity(commit=COMMIT, revision=CANDIDATE):
    return {
        "website_commit": commit,
        "revision": revision,
        "engine_version": "0.3.0",
        "engine_wheel_sha256": "3" * 64,
        "model_id": "fixture-pinned-model",
        "tablebases": "disabled",
        "backend": "fixture CPU",
    }


def release_input(operation="preview"):
    return {
        "schema": 1,
        "operation": operation,
        "source_run": 10,
        "website_commit": COMMIT,
        "image_id": "sha256:" + "4" * 64,
        "identity": identity(),
        "baseline": {
            "revision": BASELINE,
            "digest": OLD_IMAGE,
            "traffic": {BASELINE: 100},
            "identity": identity(PREVIOUS_COMMIT, BASELINE),
        },
        "candidate": {"revision": CANDIDATE, "digest": NEW_IMAGE},
        "preview_url": PREVIEW_URL,
    }


def service_document(ordinary=BASELINE, tag=None):
    entries = [{"revisionName": ordinary, "percent": 100, "latestRevision": True}]
    if tag:
        entries.append({"revisionName": tag, "tag": release.TAG, "url": PREVIEW_URL})
    return {
        "metadata": {"generation": 2},
        "spec": {"traffic": [{"latestRevision": True, "percent": 100}]},
        "status": {
            "observedGeneration": 2,
            "conditions": [{"type": "Ready", "status": "True"}],
            "latestCreatedRevisionName": CANDIDATE,
            "traffic": entries,
        },
    }


def test_traffic_uses_resolved_revision_and_ignores_zero_traffic_tag():
    assert release.traffic(service_document(tag=CANDIDATE)) == {BASELINE: 100}
    unresolved = service_document()
    unresolved["status"]["traffic"] = [{"latestRevision": True, "percent": 100}]
    with pytest.raises(ValueError, match="Unresolved serving revision"):
        release.traffic(unresolved)


@pytest.mark.parametrize("bad_traffic", [[{"revisionName": BASELINE, "percent": 99}], []])
def test_traffic_requires_complete_allocation(bad_traffic):
    with pytest.raises(ValueError, match="Unresolved traffic allocation"):
        release.traffic({"status": {"traffic": bad_traffic}})


@pytest.mark.parametrize(
    ("ordinary", "tag", "message"),
    [
        (FOREIGN, CANDIDATE, "Production changed since preview"),
        (BASELINE, FOREIGN, "Preview tag changed"),
        (BASELINE, None, "Preview tag changed"),
    ],
)
def test_preview_refuses_foreign_traffic_or_tag(ordinary, tag, message):
    with pytest.raises(ValueError, match=message):
        release.verify_preview(release_input(), service_document(ordinary, tag))


@pytest.fixture
def operator(tmp_path, monkeypatch):
    for name, value in {
        "GITHUB_REPOSITORY": evidence.REPO,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "WEBSITE_DEPLOYMENT_ENABLED": "true",
        "GITHUB_RUN_ID": "20",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_SHA": COMMIT,
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
        "ENCORE_YOUTUBE_ID": "",
    }.items():
        monkeypatch.setenv(name, value)
    state = {
        "ordinary": BASELINE,
        "tag": None,
        "calls": [],
        "probes": [],
        "records": [],
        "settled": [],
        "film": "",
    }

    def cloud(*args):
        state["calls"].append(args)
        if args[:2] == ("services", "describe"):
            return service_document(state["ordinary"], state["tag"])
        if args[:2] == ("revisions", "describe"):
            return {
                "spec": {
                    "containers": [{"env": [{"name": "ENCORE_YOUTUBE_ID", "value": state["film"]}]}]
                },
                "status": {
                    "imageDigest": OLD_IMAGE if args[2] == BASELINE else NEW_IMAGE,
                    "conditions": [{"type": "Ready", "status": "True"}],
                },
            }
        if args[0] == "deploy":
            state["film"] = next(
                arg.removeprefix("--update-env-vars=ENCORE_YOUTUBE_ID=")
                for arg in args
                if arg.startswith("--update-env-vars=ENCORE_YOUTUBE_ID=")
            )
            return {}
        if args[:2] == ("services", "update-traffic"):
            for arg in args:
                if arg.startswith("--to-revisions="):
                    state["ordinary"] = arg.split("=")[1]
                if arg.startswith("--update-tags="):
                    state["tag"] = arg.split("=")[2]
            if f"--remove-tags={release.TAG}" in args:
                state["tag"] = None
            return {}
        pytest.fail(f"Unexpected mocked cloud command: {args}")

    def probe(url, expected, revision):
        state["probes"].append((url, revision))
        return {"identity": {**expected, "revision": revision}, "samples": ["mocked legal replies"]}

    def record(data):
        state["records"].append(copy.deepcopy(data))
        return 42

    monkeypatch.setattr(release, "cloud", cloud)
    monkeypatch.setattr(release, "snapshot", lambda: copy.deepcopy(release_input()["baseline"]))
    monkeypatch.setattr(release, "published_image", lambda _data, _directory: NEW_IMAGE)
    monkeypatch.setattr(
        release,
        "arm_supervisor",
        lambda _data: {"execution": "mock-supervisor", "expires_at": 86400},
    )
    monkeypatch.setattr(release, "probe", probe)
    monkeypatch.setattr(release, "wait_preview_route", lambda *_args: {"ready_ms": 1})
    monkeypatch.setattr(release, "record_release", record)
    monkeypatch.setattr(
        release, "wait_settled", lambda *args, **kwargs: state["settled"].append((args, kwargs))
    )
    state["directory"] = tmp_path
    state["probe"] = probe
    return state


def run_operation(operator, data):
    directory = operator["directory"]
    (directory / "input.json").write_text(json.dumps(data))
    return release.execute(directory, RUNTIME_ACCOUNT)


def mutations(operator):
    return [
        args
        for args in operator["calls"]
        if args[0] == "deploy" or args[:2] == ("services", "update-traffic")
    ]


def test_preview_deploys_by_digest_without_ordinary_traffic(operator):
    result = run_operation(operator, release_input())
    assert result["status"] == "passed"
    assert result["traffic_after"] == {BASELINE: 100}
    assert operator["ordinary"] == BASELINE
    assert operator["tag"] == CANDIDATE
    commands = mutations(operator)
    assert len(commands) == 2
    assert commands[0][:2] == ("deploy", release.SERVICE)
    assert f"--image={NEW_IMAGE}" in commands[0]
    assert "--no-traffic" in commands[0]
    assert not any(arg.startswith("--tag=") for arg in commands[0])
    assert "--revision-suffix=w-10-20-1" in commands[0]
    assert commands[1] == (
        "services",
        "update-traffic",
        release.SERVICE,
        f"--update-tags={release.TAG}={CANDIDATE}",
    )
    readiness = operator["calls"].index(("revisions", "describe", CANDIDATE))
    assert operator["calls"].index(commands[0]) < readiness < operator["calls"].index(commands[1])
    assert operator["probes"] == [(PREVIEW_URL, CANDIDATE)]
    assert len(operator["records"]) == 1
    assert (
        json.loads((operator["directory"] / "release.json").read_text())["deployment_record"] == 42
    )


@pytest.mark.parametrize("drift", ["ordinary", "tag"])
def test_preview_preserves_foreign_changes_before_tag_activation(operator, monkeypatch, drift):
    original = release.cloud

    def cloud(*args):
        result = original(*args)
        if args[0] == "deploy":
            operator[drift] = FOREIGN
        return result

    monkeypatch.setattr(release, "cloud", cloud)
    with pytest.raises(ValueError, match="Service changed before preview tag activation"):
        run_operation(operator, release_input())
    assert operator[drift] == FOREIGN
    assert len(mutations(operator)) == 1
    result = json.loads((operator["directory"] / "release.json").read_text())
    assert result["status"] == "failed" and "recovery_error" in result


def test_failed_tag_activation_restores_baseline(operator, monkeypatch):
    original = release.cloud

    def cloud(*args):
        result = original(*args)
        if any(arg.startswith("--update-tags=") for arg in args):
            raise TimeoutError("Tag operation acknowledgement lost")
        return result

    monkeypatch.setattr(release, "cloud", cloud)
    with pytest.raises(TimeoutError, match="acknowledgement lost"):
        run_operation(operator, release_input())
    assert operator["ordinary"] == BASELINE and operator["tag"] is None
    result = json.loads((operator["directory"] / "release.json").read_text())
    assert result["status"] == "failed" and result["recovery"]["target"]["revision"] == BASELINE


def test_preview_preserves_tag_created_during_publication(operator, monkeypatch):
    def publish(_data, _directory):
        operator["tag"] = FOREIGN
        return NEW_IMAGE

    monkeypatch.setattr(release, "published_image", publish)
    with pytest.raises(ValueError, match="different preview appeared"):
        run_operation(operator, release_input())
    assert operator["ordinary"] == BASELINE and operator["tag"] == FOREIGN
    assert mutations(operator) == []
    assert operator["settled"] == []


def test_preview_refuses_public_tag_without_durable_supervisor(operator, monkeypatch):
    def failed(_data):
        raise ValueError("Supervisor failed to start")

    monkeypatch.setattr(release, "arm_supervisor", failed)
    with pytest.raises(ValueError, match="Supervisor failed to start"):
        run_operation(operator, release_input())
    assert mutations(operator) == []
    assert operator["ordinary"] == BASELINE and operator["tag"] is None
    result = json.loads((operator["directory"] / "release.json").read_text())
    assert result["published_image"] == NEW_IMAGE and result["status"] == "failed"


@pytest.mark.parametrize("drift", [False, True])
def test_supervisor_requires_reviewed_source_before_start(tmp_path, monkeypatch, drift):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy/preview-supervisor.yaml").write_text("reviewed workflow\n")
    monkeypatch.setattr(release.time, "time", lambda: 100)
    calls = []

    def command(*args):
        calls.append(args)
        if args[2] == "describe":
            return json.dumps(
                {
                    "sourceContents": "changed" if drift else "reviewed workflow\n",
                    "revisionId": "r1",
                    "serviceAccount": "projects/chipironchess/serviceAccounts/"
                    "website-supervisor@chipironchess.iam.gserviceaccount.com",
                }
            )
        return json.dumps(
            {
                "state": "ACTIVE",
                "name": "execution",
                "workflowRevisionId": "r1",
                "status": {"currentSteps": [{"routine": "observe", "step": "short_wait"}]},
            }
        )

    monkeypatch.setattr(release, "command", command)
    if drift:
        with pytest.raises(ValueError, match="Supervisor source drift"):
            release.arm_supervisor(release_input())
        assert len(calls) == 1
    else:
        result = release.arm_supervisor(release_input())
        inputs = json.loads(next(arg[7:] for arg in calls[1] if arg.startswith("--data=")))
        assert inputs["candidate_revision"] == CANDIDATE
        assert inputs["baseline_revision"] == BASELINE
        assert inputs["expires_at"] == 86500 and result["expires_at"] == 86500


@pytest.mark.parametrize(
    ("ordinary", "tag", "message"),
    [
        (FOREIGN, CANDIDATE, "Production changed independently"),
        (CANDIDATE, FOREIGN, "Foreign preview tag"),
    ],
)
def test_restore_refuses_other_owners_changes(operator, ordinary, tag, message):
    operator.update(ordinary=ordinary, tag=tag)
    with pytest.raises(ValueError, match=message):
        release.restore(release_input())
    assert mutations(operator) == []
    assert operator["ordinary"] == ordinary and operator["tag"] == tag


def test_failed_promotion_restores_captured_baseline(operator, monkeypatch):
    operator["tag"] = CANDIDATE

    def probe(url, expected, revision):
        if url == release.PUBLIC_URL and revision == CANDIDATE:
            raise ValueError("Candidate legal-move verification failed")
        return operator["probe"](url, expected, revision)

    monkeypatch.setattr(release, "probe", probe)
    with pytest.raises(ValueError, match="Candidate legal-move verification failed"):
        run_operation(operator, release_input("promote"))
    assert operator["ordinary"] == BASELINE and operator["tag"] is None
    commands = mutations(operator)
    assert len(commands) == 2
    assert f"--to-revisions={CANDIDATE}=100" in commands[0]
    assert f"--to-revisions={BASELINE}=100" in commands[1]
    result = json.loads((operator["directory"] / "release.json").read_text())
    assert result["status"] == "failed"
    assert result["recovery"]["target"]["revision"] == BASELINE
    assert result["recovery"]["probe"]["identity"]["website_commit"] == PREVIOUS_COMMIT
    assert operator["records"] == []
    assert len(operator["settled"]) == 1


@pytest.mark.parametrize("legacy", [False, True])
def test_rollback_summary_identifies_restored_image(operator, monkeypatch, legacy):
    operator["ordinary"] = CANDIDATE
    data = release_input("rollback")
    if legacy:
        del data["baseline"]["identity"]
        monkeypatch.setattr(release, "legacy_probe", lambda: {"scope": "legacy page only"})
    result = run_operation(operator, data)
    assert result["status"] == "passed" and operator["ordinary"] == BASELINE
    summary = (operator["directory"] / "summary.md").read_text()
    assert BASELINE in summary and OLD_IMAGE in summary
    assert NEW_IMAGE not in summary
    assert ("Legacy rollback: page availability only" in summary) == legacy


def test_failed_preview_receipt_can_prepare_explicit_rollback(tmp_path, monkeypatch):
    run = main_run()
    run.update(path=evidence.RELEASE_WORKFLOW, event="workflow_dispatch", conclusion="failure")
    receipt = release_input()
    receipt.update(run_id=10, run_attempt=1, workflow_commit=COMMIT, status="failed")
    calls = []

    def trusted(run_id, workflow, event, **kwargs):
        calls.append((run_id, workflow, event, kwargs))
        evidence.validate_run(run, workflow, event, **kwargs)
        return run

    def artifact(_run, _name, directory, *_args):
        directory.mkdir(parents=True)
        (directory / "release.json").write_text(json.dumps(receipt))
        return {}

    monkeypatch.setattr(evidence, "trusted_run", trusted)
    monkeypatch.setattr(evidence, "artifact", artifact)
    result = evidence.prepare("rollback", "10", tmp_path)
    assert result["operation"] == "rollback" and result["baseline"]["revision"] == BASELINE
    assert result["candidate"]["revision"] == CANDIDATE
    assert calls == [("10", evidence.RELEASE_WORKFLOW, "workflow_dispatch", {"recovery": True})]
    with pytest.raises(ValueError, match="Run is not eligible"):
        evidence.prepare("promote", "10", tmp_path / "promotion")


@pytest.mark.parametrize(
    "wrong",
    [None, "GITHUB_REPOSITORY", "GITHUB_REF", "GITHUB_EVENT_NAME", "WEBSITE_DEPLOYMENT_ENABLED"],
)
def test_activation_guard_requires_enabled_manual_main(monkeypatch, wrong):
    values = {
        "GITHUB_REPOSITORY": evidence.REPO,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "WEBSITE_DEPLOYMENT_ENABLED": "true",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, "unapproved" if key == wrong else value)
    if wrong:
        with pytest.raises(ValueError):
            evidence.github_guard()
    else:
        evidence.github_guard()


def test_durable_record_uses_restored_source_and_never_auto_merges(monkeypatch):
    data = release_input("rollback")
    data.update(run_id=20, workflow_commit=COMMIT, status="passed")
    posts = []
    monkeypatch.setattr(
        evidence, "post", lambda path, body: posts.append((path, body)) or {"id": 88}
    )
    assert evidence.record_release(data) == 88
    body = posts[0][1]
    assert body["ref"] == PREVIOUS_COMMIT
    assert body["auto_merge"] is False and body["required_contexts"] == []
    assert body["environment"] == "cloud-production"
    assert posts[1][0] == "deployments/88/statuses" and posts[1][1]["state"] == "success"


def test_settlement_does_not_confuse_old_ready_service_with_new_operation(monkeypatch):
    documents = iter(
        [
            {
                "metadata": {"generation": 1},
                "status": {
                    "observedGeneration": 1,
                    "latestCreatedRevisionName": BASELINE,
                    "conditions": [{"type": "Ready", "status": "True"}],
                },
            },
            {
                "metadata": {"generation": 2},
                "status": {
                    "observedGeneration": 1,
                    "latestCreatedRevisionName": CANDIDATE,
                    "conditions": [{"type": "Ready", "status": "Unknown"}],
                },
            },
            {
                "metadata": {"generation": 2},
                "status": {
                    "observedGeneration": 2,
                    "latestCreatedRevisionName": CANDIDATE,
                    "conditions": [{"type": "Ready", "status": "True"}],
                },
            },
        ]
    )
    sleeps = []
    monkeypatch.setattr(release, "service", lambda: next(documents))
    monkeypatch.setattr(release.time, "sleep", sleeps.append)
    release.wait_settled(CANDIDATE)
    assert sleeps == [5, 5]


@pytest.mark.parametrize("budgets", ["legacy", "complete", "failed"])
def test_preview_evidence_preserves_exact_source_lock_and_wheel_identity(
    monkeypatch, tmp_path, budgets
):
    verified = {"status": "passed", "website_commit": COMMIT, "image_id": "sha256:" + "c" * 64}
    lock_bytes = b"\n# exact source bytes\nchipiron==0.3.0\n\n"
    wheel_hash = "d" * 64
    monkeypatch.setattr(evidence, "trusted_run", lambda *_: main_run())
    monkeypatch.setattr(evidence, "verify_archive", lambda *_: verified)
    monkeypatch.setattr(evidence, "command", lambda *_: '{"id":"model@immutable"}')
    monkeypatch.setattr(evidence.subprocess, "check_output", lambda *_args, **_kwargs: lock_bytes)

    def artifact(_run, name, directory, *_args):
        directory.mkdir(parents=True)
        if "evidence" in name:
            allowed, required, _limit = _args
            assert {"phase-timings.jsonl", "cache-receipt.json", "build-progress.jsonl"} <= set(
                allowed
            )
            assert "phase-timings.jsonl" not in required  # Older qualified artifacts still work.
            workflow = yaml.safe_load(
                (Path(__file__).parents[1] / ".github/workflows/ci.yaml").read_text()
            )
            upload = next(
                step["with"]
                for step in workflow["jobs"]["consumer"]["steps"]
                if step.get("with", {}).get("name", "").startswith("website-evidence-")
            )
            patterns = [Path(p).name for p in upload["path"].splitlines()]
            assert all(
                any(fnmatch.fnmatch(name, pattern) for name in allowed) for pattern in patterns
            )
            assert all(
                any(fnmatch.fnmatch(name, pattern) for pattern in patterns) for name in allowed
            )
            (directory / "image-archive-receipt.json").write_text(json.dumps(verified))
            container = {"results": [{"identity": {"website_commit": COMMIT}}]}
            if budgets != "legacy":
                receipt, container_budget = budget_evidence()
                container.update(container_budget)
                if budgets == "failed":
                    receipt["status"] = "failed"
                (directory / "search-budget-receipt.json").write_text(json.dumps(receipt))
            (directory / "container-receipt.json").write_text(json.dumps(container))
            (directory / "package-wheel.sha256").write_text(
                f"{wheel_hash}  work/dist/website.whl\n"
            )
        return {"name": name}

    monkeypatch.setattr(evidence, "artifact", artifact)
    if budgets == "failed":
        with pytest.raises(ValueError, match="Search-budget qualification failed"):
            evidence.prepare("preview", "10", tmp_path)
        return
    data = evidence.prepare("preview", "10", tmp_path)
    assert data["lock_sha256"] == hashlib.sha256(lock_bytes).hexdigest()
    assert data["website_wheel_sha256"] == wheel_hash
    assert data["image_id"] == verified["image_id"]


def budget_evidence():
    pairs = [
        {
            "history": history,
            "budget": budget,
            "identity": {"website_commit": COMMIT},
            "refusal_and_session_checks": "passed",
            "samples": [
                {
                    "phase": phase,
                    "status": 200,
                    "response": {"search": {"tree_branch_limit": budget}},
                }
                for phase in ("fresh", "warm")
            ],
        }
        for history in ("opening", "developed", "reduced_material")
        for budget in (500, 1000)
    ]
    receipt = {
        "status": "passed",
        "website_commit": COMMIT,
        "image_id": "sha256:" + "c" * 64,
        "results": pairs,
    }
    return receipt, {
        "image_id": receipt["image_id"],
        "search_budget_qualification": copy.deepcopy(pairs),
    }


@pytest.mark.parametrize(
    "failure",
    [
        "missing",
        "unbound",
        "source",
        "image",
        "container_image",
        "partial",
        "duplicate",
        "container",
        "pair_source",
        "refusals",
        "warm",
        "response",
        "threshold",
    ],
)
def test_search_budget_release_refuses_incomplete_or_unbound_evidence(tmp_path, failure):
    receipt, container = budget_evidence()
    if failure == "unbound":
        container.pop("search_budget_qualification")
    elif failure == "source":
        receipt["website_commit"] = PREVIOUS_COMMIT
    elif failure == "image":
        receipt["image_id"] = "sha256:" + "e" * 64
    elif failure == "container_image":
        container["image_id"] = "sha256:" + "e" * 64
    elif failure in (
        "partial",
        "duplicate",
        "pair_source",
        "refusals",
        "warm",
        "response",
        "threshold",
    ):
        pairs = receipt["results"]
        if failure == "partial":
            pairs.pop()
        elif failure == "duplicate":
            pairs[-1] = copy.deepcopy(pairs[0])
        elif failure == "pair_source":
            pairs[0]["identity"]["website_commit"] = PREVIOUS_COMMIT
        elif failure == "refusals":
            pairs[0]["refusal_and_session_checks"] = "failed"
        elif failure == "warm":
            pairs[0]["samples"].pop()
        elif failure == "response":
            pairs[0]["samples"][0]["status"] = 503
        elif failure == "threshold":
            pairs[0]["samples"][0]["response"]["search"]["tree_branch_limit"] = 2000
        container["search_budget_qualification"] = copy.deepcopy(pairs)
    elif failure == "container":
        container["search_budget_qualification"][0]["budget"] = 2000
    path = tmp_path / "search-budget-receipt.json"
    if failure != "missing":
        path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError):
        evidence.verify_search_budgets(path, container, COMMIT, "sha256:" + "c" * 64)


@pytest.mark.parametrize("mode", ["transient", "persistent", "forbidden", "wrong_identity"])
def test_preview_route_startup_wait_is_bounded_and_never_retries_identity(monkeypatch, mode):
    clock = [0]
    calls = []
    expected = release_input()["identity"]
    monkeypatch.setattr(release.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        release.time, "sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds)
    )

    def opening(url, **_kwargs):
        assert url == PREVIEW_URL + "/version", "Public probes must avoid reserved z paths"
        calls.append(url)
        if mode in ("persistent", "forbidden") or (mode == "transient" and len(calls) <= 2):
            raise release.urllib.error.HTTPError(
                url, 403 if mode == "forbidden" else 404, "edge", {}, None
            )
        payload = {**expected, "revision": FOREIGN if mode == "wrong_identity" else CANDIDATE}
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(release.urllib.request, "urlopen", opening)
    if mode == "transient":
        assert release.wait_preview_route(PREVIEW_URL, expected, CANDIDATE) == {"ready_ms": 10000}
    elif mode == "persistent":
        with pytest.raises(ValueError, match="120 seconds"):
            release.wait_preview_route(PREVIEW_URL, expected, CANDIDATE)
        assert clock[0] == 120
    elif mode == "forbidden":
        with pytest.raises(release.urllib.error.HTTPError):
            release.wait_preview_route(PREVIEW_URL, expected, CANDIDATE)
        assert clock[0] == 0
    else:
        with pytest.raises(ValueError, match="identity mismatch"):
            release.wait_preview_route(PREVIEW_URL, expected, CANDIDATE)
        assert clock[0] == 0


@pytest.mark.parametrize("film", ["", "_-OYOEZ-cIw", "abcdefghijk"])
def test_preview_pins_film_in_revision_and_receipt(operator, monkeypatch, film):
    monkeypatch.setenv("ENCORE_YOUTUBE_ID", film)
    result = run_operation(operator, release_input())
    assert result["encore_youtube_id"] == film
    assert f"--update-env-vars=ENCORE_YOUTUBE_ID={film}" in mutations(operator)[0]
    assert operator["film"] == film
    # Promotion must use the recorded candidate setting, not a later variable edit.
    monkeypatch.setenv("ENCORE_YOUTUBE_ID", "otherfilm00")
    result["operation"] = "promote"
    promoted = run_operation(operator, result)
    assert promoted["encore_youtube_id"] == film
    assert operator["ordinary"] == CANDIDATE


@pytest.mark.parametrize("film", ["https://youtu.be/_-OYOEZ-cIw", "_-OYOEZ-cIw\n", "short"])
def test_invalid_film_refuses_before_cloud_operations(operator, monkeypatch, film):
    monkeypatch.setenv("ENCORE_YOUTUBE_ID", film)
    with pytest.raises(ValueError, match="eleven-character"):
        run_operation(operator, release_input())
    assert operator["calls"] == []


def test_film_configuration_mismatch_refuses_promotion(operator, monkeypatch):
    monkeypatch.setenv("ENCORE_YOUTUBE_ID", "_-OYOEZ-cIw")
    result = run_operation(operator, release_input())
    operator["film"] = "abcdefghijk"
    result["operation"] = "promote"
    before = len(mutations(operator))
    with pytest.raises(ValueError, match="film configuration mismatch"):
        run_operation(operator, result)
    assert len(mutations(operator)) == before
    assert operator["ordinary"] == BASELINE
