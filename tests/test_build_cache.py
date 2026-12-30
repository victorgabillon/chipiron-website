"""Tiny cache fixtures; no Docker, package installation, network or engine searches."""

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml

from scripts import build_cache as cache
from tests.test_image_archive import image_entries, write_fixture

ROOT = Path(__file__).resolve().parents[1]
INFO = {
    "ServerVersion": "fixture",
    "Driver": "overlayfs",
    "DriverStatus": [["driver-type", "io.containerd.snapshotter.v1"]],
}
COMMIT = "a" * 40


@pytest.fixture(autouse=True)
def isolated_timing_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(tmp_path / "timings.jsonl"))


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
        "tests/test_search_budget_probe.py",
        "scripts/check_installed.py",
        "tests/browser-smoke.mjs",
        "scripts/check_container.py",
        "scripts.build_cache build",
    ):
        assert required in checks
    assert "BROWSER_SCOPE" not in checks
    assert "timeout 90" in checks and "timeout 60" in checks and "timeout 330" in checks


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
    assert key(source, info=changed)["layer_mode"] == "verified-inline-image"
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
    directory.mkdir(parents=True, exist_ok=True)
    entries, receipt = image_entries(inline_cache=True)
    paths = write_fixture(directory, entries, receipt)
    proof = cache.verify_archive(*paths, require_inline_cache=True)
    (directory / "image-archive-receipt.json").write_text(json.dumps(proof))
    (directory / "website-cache.json").write_text(
        json.dumps({"schema": 2, "key": key, "producer_commit": COMMIT})
    )
    return paths[0]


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
        path.symlink_to(tmp_path / "container-receipt.json")
    else:
        (tmp_path / "unexpected").write_text("extra")
    with pytest.raises((ValueError, FileNotFoundError)):
        cache.verify_layers(tmp_path, "foreign" if damage == "key" else "fixture")


@pytest.mark.parametrize("hit", [False, True])
def test_build_keeps_exact_source_and_final_image_for_miss_and_verified_hit(
    tmp_path, monkeypatch, hit
):
    layers = tmp_path / "layers"
    monkeypatch.setattr(cache, "LAYERS", layers)
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(tmp_path / "timings.jsonl"))
    if hit:
        layer_fixture(layers)
        proof = cache.verify_layers(layers, "fixture")
        monkeypatch.setattr(
            cache.subprocess,
            "check_output",
            lambda *_args, **_kw: json.dumps(
                [
                    {
                        "Id": proof["image_id"],
                        "Config": {"Labels": {"org.opencontainers.image.revision": COMMIT}},
                    }
                ]
            ),
        )
    calls = []
    monkeypatch.setattr(cache.subprocess, "run", lambda command, **_kwargs: calls.append(command))
    cache.build(tmp_path, "fixture", "fixture" if hit else "", "b" * 40)
    command = calls[-1]
    assert command[-1] == "." and "--load" in command
    assert "WEBSITE_COMMIT=" + "b" * 40 in command and "chipiron-website:" + "b" * 40 in command
    assert ("--cache-from" in command) == hit
    assert "BUILDKIT_INLINE_CACHE=1" in command
    assert "--push" not in command and "--cache-to" not in command
    assert len(calls) == (3 if hit else 1)


def test_loaded_cache_identity_must_match_archive_before_build(tmp_path, monkeypatch):
    layers = tmp_path / "layers"
    layer_fixture(layers)
    monkeypatch.setattr(cache, "LAYERS", layers)
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(tmp_path / "timings.jsonl"))
    monkeypatch.setattr(cache.subprocess, "check_output", lambda *_a, **_k: '[{"Id":"wrong"}]')
    calls = []
    monkeypatch.setattr(cache.subprocess, "run", lambda command, **_kw: calls.append(command))
    with pytest.raises(ValueError, match="identity"):
        cache.build(tmp_path, "fixture", "fixture", COMMIT)
    assert len(calls) == 1 and calls[0][:3] == ["docker", "image", "load"]


def test_seed_reuses_only_verified_current_main_archive_without_copying_bytes(
    tmp_path, monkeypatch
):
    work = tmp_path / "work"
    layer_fixture(work)
    monkeypatch.setattr(cache, "LAYERS", tmp_path / "cache")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    with pytest.raises(ValueError, match="protected-main"):
        cache.seed(tmp_path, "fixture", COMMIT)
    for key, value in dict(
        GITHUB_EVENT_NAME="push",
        GITHUB_REF="refs/heads/main",
        GITHUB_REF_PROTECTED="true",
        GITHUB_REPOSITORY="victorgabillon/chipiron-website",
    ).items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match="exact main"):
        cache.seed(tmp_path, "fixture", "b" * 40)
    cache.seed(tmp_path, "fixture", COMMIT)
    assert (cache.LAYERS / "image.tar.gz").stat().st_ino == (work / "image.tar.gz").stat().st_ino
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(tmp_path / "timings.jsonl"))
    assert cache.verify_layers(cache.LAYERS, "fixture")["website_commit"] == COMMIT
    with pytest.raises(FileExistsError):
        cache.seed(tmp_path, "fixture", COMMIT)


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
