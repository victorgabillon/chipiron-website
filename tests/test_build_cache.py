"""Tiny cache fixtures; no Docker, package installation, network or engine searches."""

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml

from scripts import build_cache as cache

ROOT = Path(__file__).resolve().parents[1]
INFO = {
    "ServerVersion": "fixture",
    "Driver": "overlayfs",
    "DriverStatus": [["driver-type", "io.containerd.snapshotter.v1"]],
}
COMMIT = "a" * 40


@pytest.fixture
def source(tmp_path, monkeypatch):
    for name in (*cache.WHEEL_INPUTS, *cache.LAYER_INPUTS):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(tmp_path / "timings.jsonl"))
    return tmp_path


def key(root, **changes):
    options = dict(
        info=INFO, buildx="fixture-buildx", system="Linux", machine="x86_64", python="3.14.6"
    )
    options.update(changes)
    return cache.keys(root, **options)


@pytest.mark.parametrize("name", (*cache.WHEEL_INPUTS, *cache.LAYER_INPUTS))
def test_dependency_recipe_model_and_policy_changes_invalidate_layers(source, name):
    previous = key(source)
    with (source / name).open("a") as output:
        output.write("\n# fixture mutation\n")
    updated = key(source)
    assert previous["layer_key"] != updated["layer_key"]
    assert (previous["wheel_key"] != updated["wheel_key"]) == (name in cache.WHEEL_INPUTS)


def test_source_copy_reuses_dependencies_but_build_still_consumes_current_context(source):
    previous = key(source)
    (source / "flaskapp/morpion.py").write_text("changed adapter\n")
    assert key(source) == previous
    # Reuse is independent of test selection: the workflow has no presentation bypass.
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yaml").read_text())
    steps = workflow["jobs"]["consumer"]["steps"]
    checks = "\n".join(step.get("run", "") for step in steps if not step.get("if"))
    for required in (
        "tests/test_api.py",
        "tests/test_search.py",
        "tests/test_morpion.py",
        "scripts/check_installed.py",
        "tests/browser-smoke.mjs",
        "scripts/check_container.py",
        "scripts.build_cache build",
    ):
        assert required in checks
    assert "BROWSER_SCOPE" not in checks
    assert "timeout 90" in checks and "timeout 60" in checks and "timeout 150" in checks


@pytest.mark.parametrize(
    "changes", [{"python": "3.15.0"}, {"machine": "arm64"}, {"system": "Windows"}]
)
def test_unqualified_platform_is_refused(source, changes):
    with pytest.raises(ValueError, match="qualified"):
        key(source, **changes)


def test_base_pin_and_builder_changes_are_explicit(source):
    changed = copy.deepcopy(INFO)
    changed["ServerVersion"] = "different"
    assert key(source, info=changed)["layer_key"] != key(source)["layer_key"]
    assert key(source, buildx="different")["layer_key"] != key(source)["layer_key"]
    changed["DriverStatus"] = []
    assert key(source, info=changed)["layer_enabled"] == "false"
    (source / "Dockerfile.web").write_text("FROM python:latest\n")
    with pytest.raises(ValueError, match="digest-pinned"):
        key(source)


@pytest.mark.parametrize(
    "field,value",
    [
        ("GITHUB_EVENT_NAME", "pull_request"),
        ("GITHUB_EVENT_NAME", "workflow_dispatch"),
        ("GITHUB_REF", "refs/heads/feature"),
        ("GITHUB_REF_PROTECTED", "false"),
        ("GITHUB_REPOSITORY", "other/repository"),
    ],
)
def test_cache_writer_requires_protected_main_push(field, value):
    env = {
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REF_PROTECTED": "true",
        "GITHUB_REPOSITORY": "victorgabillon/chipiron-website",
    }
    assert cache.can_save(env)
    env[field] = value
    assert not cache.can_save(env)


def test_cache_key_misses_are_safe_but_prefix_matches_are_refused():
    cache.exact_restore("exact", "")
    cache.exact_restore("exact", "exact")
    with pytest.raises(ValueError, match="Partial"):
        cache.exact_restore("exact", "exact-but-different")


def test_restored_wheels_are_hash_verified_before_installation(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    content = b"tiny fixture, never installed"
    digest = hashlib.sha256(content).hexdigest()
    (root / "requirements.lock").write_text(f"fixture==1 --hash=sha256:{digest}\n")
    (root / "requirements-dev.lock").write_text("-r requirements.lock\n")
    assert cache.verify_wheels(root, wheels) == 0
    path = wheels / "fixture.whl"
    path.write_bytes(content)
    assert cache.verify_wheels(root, wheels) == 1
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Unapproved"):
        cache.verify_wheels(root, wheels)
    path.unlink()
    path.symlink_to(root / "requirements.lock")
    with pytest.raises(ValueError, match="regular"):
        cache.verify_wheels(root, wheels)


def layer_fixture(directory, key="fixture"):
    (directory / "blobs/sha256").mkdir(parents=True)

    def blob(content):
        digest = hashlib.sha256(content).hexdigest()
        (directory / "blobs/sha256" / digest).write_bytes(content)
        return {"digest": "sha256:" + digest}

    layer = blob(b"tiny layer")
    config = blob(b"{}")
    manifest = blob(json.dumps({"config": config, "layers": [layer]}).encode())
    (directory / "index.json").write_text(json.dumps({"schemaVersion": 2, "manifests": [manifest]}))
    (directory / "oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}')
    (directory / "website-cache.json").write_text(
        json.dumps({"schema": 1, "key": key, "producer_commit": COMMIT})
    )
    return directory / "blobs/sha256" / layer["digest"][7:]


@pytest.mark.parametrize("damage", ["bytes", "missing", "key", "link", "extra"])
def test_layer_cache_refuses_damage_or_foreign_contract(tmp_path, damage):
    path = layer_fixture(tmp_path)
    cache.verify_layers(tmp_path, "fixture")
    if damage == "bytes":
        path.write_bytes(b"modified")
    elif damage == "missing":
        path.unlink()
    elif damage == "key":
        pass
    elif damage == "link":
        path.unlink()
        path.symlink_to(tmp_path / "index.json")
    else:
        (tmp_path / "unexpected").write_text("extra")
    with pytest.raises((ValueError, FileNotFoundError)):
        cache.verify_layers(tmp_path, "foreign" if damage == "key" else "fixture")


@pytest.mark.parametrize(
    "enabled,hit,writer",
    [(False, False, False), (True, False, False), (True, True, False), (True, False, True)],
)
def test_build_keeps_exact_source_and_final_image_for_miss_hit_and_unsupported_driver(
    tmp_path, monkeypatch, enabled, hit, writer
):
    layers = tmp_path / "layers"
    monkeypatch.setattr(cache, "LAYERS", layers)
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(tmp_path / "timings.jsonl"))
    if hit:
        layer_fixture(layers)
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if writer and enabled:
            layer_fixture(layers)

    monkeypatch.setattr(cache.subprocess, "run", run)
    cache.build(tmp_path, "fixture", "fixture" if hit else "", enabled, writer, COMMIT)
    command = calls[0]
    assert command[-1] == "." and "--load" in command
    assert f"WEBSITE_COMMIT={COMMIT}" in command and f"chipiron-website:{COMMIT}" in command
    assert ("--cache-from" in command) == (enabled and hit)
    assert ("--cache-to" in command) == (enabled and writer and not hit)
    assert "--push" not in command and "--no-cache" not in command


def test_workflow_only_saves_caches_after_full_main_archive_gate():
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yaml").read_text())
    steps = workflow["jobs"]["consumer"]["steps"]
    archive = next(i for i, step in enumerate(steps) if "archive_verify" in step.get("run", ""))
    restores = [s for s in steps if "actions/cache/restore@" in s.get("uses", "")]
    assert len(restores) == 2 and all("restore-keys" not in s["with"] for s in restores)
    saves = [(i, s) for i, s in enumerate(steps) if "actions/cache/save@" in s.get("uses", "")]
    assert len(saves) == 2
    for i, step in saves:
        assert i > archive and "success()" in step["if"] and "can_save == 'true'" in step["if"]
    assert workflow["permissions"] == {"contents": "read"}
    assert not any("setup-buildx" in s.get("uses", "") for s in steps)
    # YAML 1.1 reads the workflow's `on` key as True.
    assert "workflow_dispatch" in workflow[True]
    assert "workflow_dispatch" in steps[archive]["if"]
    image_upload = next(
        s for s in steps if s.get("with", {}).get("name", "").startswith("website-image-")
    )
    assert image_upload["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
