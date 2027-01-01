"""Bounded, argument-free timing receipts; measurements never replace validation."""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

PHASES = {
    "dependency_download",
    "dependency_install",
    "dependency_verify",
    "consumer_checks",
    "wheel_build",
    "wheel_install",
    "installed_check",
    "browser_check",
    "editorial_browser_check",
    "container_build",
    "container_check",
    "archive_pipeline",
    "image_save_stream",
    "gzip_stream",
    "archive_checksum",
    "archive_verify",
    "artifact_download",
    "artifact_checksum",
    "artifact_extract",
    "release_archive_verify",
    "docker_load",
    "registry_push",
    "revision_import",
    "container_dependency_install",
    "image_export",
    "cache_export",
    "cache_archive_verify",
    "cache_image_load",
}


def record(phase, elapsed_ms, status, **measurements):
    if phase not in PHASES:
        raise ValueError("Unknown timing phase")
    row = {"schema": 1, "phase": phase, "elapsed_ms": round(elapsed_ms, 2), "status": status}
    # Callers supply only numeric/boolean measurement fields, never command arguments,
    # exceptions, environment dumps, URLs, credentials or BuildKit vertex names.
    if set(measurements) - {"cached", "overlapping", "reported_by_buildkit", "bytes"}:
        raise ValueError("Unknown timing measurement")
    if any(
        type(value) is not (int if key == "bytes" else bool) for key, value in measurements.items()
    ):
        raise ValueError("Timing measurements must be numeric/boolean")
    row.update(measurements)
    commit = os.environ.get("GITHUB_SHA", "")
    if re.fullmatch(r"[a-f0-9]{40}", commit):
        row["website_commit"] = commit
    try:
        path = Path(os.environ.get("PHASE_TIMINGS_FILE", "work/phase-timings.jsonl"))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as output:
            output.write(json.dumps(row) + "\n")
    except OSError:
        # Observability must not mask a release failure or interrupt its recovery.
        print("Timing receipt unavailable.", file=sys.stderr)


@contextmanager
def measure(phase, **measurements):
    if phase not in PHASES:
        raise ValueError("Unknown timing phase")
    started = time.monotonic()
    status = "failed"
    try:
        yield
        status = "passed"
    finally:
        record(phase, (time.monotonic() - started) * 1000, status, **measurements)


def save_archive(image, destination):
    """Keep the existing streaming pipeline, with explicit overlapping lifetimes."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with measure("archive_pipeline"), destination.open("xb") as output:
        producer = subprocess.Popen(["docker", "image", "save", image], stdout=subprocess.PIPE)
        compressor = None
        try:
            compressor = subprocess.Popen(["gzip"], stdin=producer.stdout, stdout=output)
            producer.stdout.close()
            saved = producer.wait()
            record(
                "image_save_stream",
                (time.monotonic() - started) * 1000,
                "passed" if saved == 0 else "failed",
                overlapping=True,
            )
            compressed = compressor.wait()
            record(
                "gzip_stream",
                (time.monotonic() - started) * 1000,
                "passed" if compressed == 0 else "failed",
                overlapping=True,
            )
            if saved or compressed:
                raise RuntimeError("Image save/compression failed; archive is unqualified")
        finally:
            for child in (producer, compressor):
                if child is not None and child.poll() is None:
                    child.kill()
                    child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=sorted(PHASES | {"save-archive"}))
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    if args.phase == "save-archive":
        if len(command) != 2:
            parser.error("save-archive takes image and destination")
        save_archive(*command)
    else:
        if not command:
            parser.error("A command is required")
        with measure(args.phase):
            subprocess.run(command, check=True)


if __name__ == "__main__":

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    main()
