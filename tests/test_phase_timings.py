"""Deterministic timing/failure fixtures; no real builds, engines or cloud operations."""

import io
import json
import re
from pathlib import Path

import pytest
import yaml

from scripts import build_cache
from scripts import phase_timings as timing


@pytest.fixture
def receipt(tmp_path, monkeypatch):
    path = tmp_path / "timings.jsonl"
    monkeypatch.setenv("PHASE_TIMINGS_FILE", str(path))
    return path


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_ci_timing_commands_accept_registered_phases(receipt, monkeypatch):
    workflow = yaml.safe_load(Path(".github/workflows/ci.yaml").read_text())
    phases = [
        phase
        for step in workflow["jobs"]["consumer"]["steps"]
        for phase in re.findall(
            r"\b(?:scripts\.phase_timings|phase_timings\.py[\"']?) ([a-z_]+) --",
            step.get("run", ""),
        )
    ]
    assert phases
    commands = []
    monkeypatch.setattr(
        timing.subprocess, "run", lambda command, **kwargs: commands.append((command, kwargs))
    )
    for phase in phases:
        monkeypatch.setattr(timing.sys, "argv", ["phase_timings", phase, "--", "fixture"])
        timing.main()
    assert commands == [(["fixture"], {"check": True})] * len(phases)
    assert [row["phase"] for row in rows(receipt)] == phases
    assert all(row["status"] == "passed" for row in rows(receipt))


def test_failure_timing_contains_no_arguments_secrets_or_exception_text(receipt, monkeypatch):
    ticks = iter([1.0, 1.125])
    monkeypatch.setattr(timing.time, "monotonic", lambda: next(ticks))
    monkeypatch.setenv("GITHUB_SHA", "not-a-commit-secret")
    with pytest.raises(RuntimeError, match="private argument"):
        with timing.measure("registry_push"):
            raise RuntimeError("private argument and credential must not be recorded")
    assert rows(receipt) == [
        {"schema": 1, "phase": "registry_push", "elapsed_ms": 125, "status": "failed"}
    ]


def test_observation_write_failure_does_not_replace_operation_failure(receipt, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise OSError("private path")

    monkeypatch.setattr(Path, "open", unavailable)
    with pytest.raises(RuntimeError, match="original"):
        with timing.measure("revision_import"):
            raise RuntimeError("original")


@pytest.mark.parametrize(
    "phase,fields",
    [
        ("unknown-secret", {}),
        ("registry_push", {"command": "private"}),
        ("registry_push", {"cached": "private"}),
    ],
)
def test_timing_schema_refuses_arbitrary_text(receipt, phase, fields):
    with pytest.raises(ValueError):
        timing.record(phase, 1, "passed", **fields)
    assert not receipt.exists()


@pytest.mark.parametrize("save_code,gzip_code", [(0, 0), (1, 0), (0, 1)])
def test_streamed_archive_requires_both_processes_and_labels_overlap(
    receipt, tmp_path, monkeypatch, save_code, gzip_code
):
    commands = []

    class Process:
        def __init__(self, code):
            self.code = code
            self.stdout = io.BytesIO(b"fixture")

        def wait(self):
            return self.code

        def poll(self):
            return self.code

    processes = iter([Process(save_code), Process(gzip_code)])

    def start(command, **_kwargs):
        commands.append(command)
        return next(processes)

    monkeypatch.setattr(timing.subprocess, "Popen", start)
    if save_code or gzip_code:
        with pytest.raises(RuntimeError, match="unqualified"):
            timing.save_archive("fixture", tmp_path / "archive.gz")
    else:
        timing.save_archive("fixture", tmp_path / "archive.gz")
    assert commands == [["docker", "image", "save", "fixture"], ["gzip"]]
    measurements = rows(receipt)
    assert all(row["overlapping"] for row in measurements[:2])
    assert measurements[-1]["status"] == ("failed" if save_code or gzip_code else "passed")


def test_compressor_start_failure_reaps_started_producer(receipt, tmp_path, monkeypatch):
    class Producer:
        stdout = io.BytesIO()
        killed = False
        waited = False

        def poll(self):
            return None

        def kill(self):
            self.killed = True

        def wait(self):
            self.waited = True

    producer = Producer()

    def start(command, **_kwargs):
        if command[0] == "gzip":
            raise OSError("fixture spawn failure")
        return producer

    monkeypatch.setattr(timing.subprocess, "Popen", start)
    with pytest.raises(OSError):
        timing.save_archive("fixture", tmp_path / "archive.gz")
    assert producer.killed and producer.waited
    assert rows(receipt)[-1]["status"] == "failed"


def test_buildkit_reports_only_available_vertex_durations(receipt, tmp_path):
    path = tmp_path / "progress.jsonl"
    events = [
        "not-json",
        json.dumps({"vertexes": None}),
        json.dumps({"vertexes": [None]}),
        json.dumps({"id": "invalid-name", "name": None}),
        json.dumps(
            {
                "id": "install",
                "name": "[3/5] RUN python -m pip install private-argument",
                "started": "2026-01-01T00:00:00Z",
            }
        ),
        json.dumps({"id": "install", "completed": "2026-01-01T00:00:02Z", "cached": True}),
        json.dumps(
            {
                "vertexes": [
                    {
                        "digest": "export",
                        "name": "exporting to image",
                        "started": "2026-01-01T00:00:01Z",
                        "completed": "2026-01-01T00:00:04Z",
                    }
                ]
            }
        ),
        json.dumps({"id": "missing", "name": "exporting cache to client directory"}),
    ]
    path.write_text("\n".join(events))
    build_cache.buildkit_timings(path)
    measurements = rows(receipt)
    assert [(r["phase"], r["elapsed_ms"]) for r in measurements] == [
        ("container_dependency_install", 2000),
        ("image_export", 3000),
    ]
    assert measurements[0]["cached"]
    assert all(r["overlapping"] and r["reported_by_buildkit"] for r in measurements)
    assert "private-argument" not in receipt.read_text()


def test_unreadable_build_progress_does_not_mask_build_failure(tmp_path):
    path = tmp_path / "progress.jsonl"
    path.write_bytes(b"\xff")
    build_cache.buildkit_timings(path)
