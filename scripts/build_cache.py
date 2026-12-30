"""Exact-key wheel/BuildKit reuse in ordinary CI; never a qualification shortcut."""

import argparse
import hashlib
import json
import os
import platform
import re
import signal
import subprocess
from datetime import datetime
from pathlib import Path

from scripts.check_image_archive import verify_archive
from scripts.phase_timings import measure, record

ROOT = Path(__file__).resolve().parents[1]
WHEELS = Path("/tmp/website-wheels")
LAYERS = ROOT / "work/layer-cache"
SHA = re.compile(r"[a-f0-9]{64}\Z")
WHEEL_INPUTS = ("pyproject.toml", "requirements.lock", "requirements-dev.lock")
LAYER_INPUTS = (
    "Dockerfile.web",
    ".dockerignore",
    ".github/workflows/ci.yaml",
    "scripts/build_cache.py",
    "scripts/check_image_archive.py",
    "flaskapp/identity.py",
    "flaskapp/models/prelu_no_bug/manifest.json",
)


def fingerprint(root, names, context):
    digest = hashlib.sha256(json.dumps(context, sort_keys=True).encode())
    for name in names:
        digest.update(name.encode() + b"\0" + (root / name).read_bytes() + b"\0")
    return digest.hexdigest()


def keys(root, info, buildx, system, machine, python):
    if (system, machine, python) != ("Linux", "x86_64", "3.14.6"):
        raise ValueError("Cache requires the qualified Linux x86_64 / Python 3.14.6 platform")
    if not re.search(
        r"^FROM \S+@sha256:[a-f0-9]{64}$", (root / "Dockerfile.web").read_text(), re.M
    ):
        raise ValueError("Docker base must remain digest-pinned")
    wheel = "website-wheels-v1-" + fingerprint(root, WHEEL_INPUTS, [system, machine, python])
    layer = "website-layers-v2-" + fingerprint(
        root, LAYER_INPUTS, [wheel, info.get("ServerVersion"), info.get("Driver"), buildx]
    )
    return {"wheel_key": wheel, "layer_key": layer, "layer_mode": "verified-inline-image"}


def can_save(env):
    return (
        env.get("GITHUB_REPOSITORY") == "victorgabillon/chipiron-website"
        and env.get("GITHUB_EVENT_NAME") == "push"
        and env.get("GITHUB_REF") == "refs/heads/main"
        and env.get("GITHUB_REF_PROTECTED") == "true"
    )


def exact_restore(expected, matched):
    if matched and matched != expected:
        raise ValueError("Partial or foreign cache key refused")


def files_bounded(directory, max_bytes):
    if directory.is_symlink():
        raise ValueError("Cache links are refused")
    files, total = [], 0
    for path in directory.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Cache must contain regular files/directories only")
        if path.is_file():
            total += path.stat().st_size
            files.append(path)
            if total > max_bytes or len(files) > 10000:
                raise ValueError("Cache exceeds its size/count bound")
    return files


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verify_wheels(root, directory):
    approved = set()
    for name in ("requirements.lock", "requirements-dev.lock"):
        approved.update(re.findall(r"--hash=sha256:([a-f0-9]{64})", (root / name).read_text()))
    if not approved:
        raise ValueError("Missing approved wheel hashes")
    files = files_bounded(directory, 1024**3)
    for path in files:
        if path.parent != directory or path.suffix != ".whl" or file_hash(path) not in approved:
            raise ValueError("Unapproved or damaged cached wheel")
    return len(files)


CACHE_FILES = {
    "image.tar.gz",
    "image.tar.gz.sha256",
    "container-receipt.json",
    "image-archive-receipt.json",
    "website-cache.json",
}


def verify_layers(directory, key):
    files = files_bounded(directory, 2 * 1024**3)
    if {path.relative_to(directory).as_posix() for path in files} != CACHE_FILES:
        raise ValueError("Missing or unexpected cache files")
    for path in files:
        if path.name != "image.tar.gz" and path.stat().st_size > 1024**2:
            raise ValueError("Oversized cache metadata")
    contract = json.loads((directory / "website-cache.json").read_text())
    if contract.get("schema") != 2 or contract.get("key") != key:
        raise ValueError("Layer cache contract mismatch")
    with measure("cache_archive_verify"):
        result = verify_archive(
            directory / "image.tar.gz",
            directory / "image.tar.gz.sha256",
            directory / "container-receipt.json",
            require_inline_cache=True,
        )
    if result != json.loads((directory / "image-archive-receipt.json").read_text()):
        raise ValueError("Cache archive proof differs")
    if result["website_commit"] != contract.get("producer_commit"):
        raise ValueError("Cache producer identity differs")
    return result


def seed(root, key, commit):
    """Reuse the archive already qualified in this job; no second export/compression."""
    if not can_save(os.environ):
        raise ValueError("Only protected-main push may seed a cache")
    proof = json.loads((root / "work/image-archive-receipt.json").read_text())
    if proof.get("status") != "passed" or proof.get("website_commit") != commit:
        raise ValueError("Cache requires this exact main image's archive proof")
    LAYERS.mkdir()  # An existing restore/export must never be overwritten.
    for name in CACHE_FILES - {"website-cache.json"}:
        (LAYERS / name).hardlink_to(root / "work" / name)
    (LAYERS / "website-cache.json").write_text(
        json.dumps(
            {
                "schema": 2,
                "key": key,
                "producer_commit": commit,
            }
        )
        + "\n"
    )
    files_bounded(LAYERS, 2 * 1024**3)


def buildkit_timings(path):
    """Vertex durations can overlap; absent fields remain unreported, never inferred."""
    vertices = {}
    if not path.is_file():
        return
    try:
        lines = path.read_text().splitlines()
    except OSError, UnicodeError:
        return
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        batch = event.get("vertexes", [event])
        if not isinstance(batch, list):
            continue
        for vertex in batch:
            if not isinstance(vertex, dict):
                continue
            identity = vertex.get("digest", vertex.get("id"))
            if isinstance(identity, str):
                vertices.setdefault(identity, {}).update(vertex)
    for vertex in vertices.values():
        name = vertex.get("name", "")
        if not isinstance(name, str):
            continue
        phase = (
            "container_dependency_install"
            if "pip install" in name
            else {
                "exporting to image": "image_export",
                "exporting cache to client directory": "cache_export",
                "preparing layers for inline cache": "cache_export",
            }.get(name)
        )
        if not phase or not vertex.get("started") or not vertex.get("completed"):
            continue
        try:
            elapsed = (
                datetime.fromisoformat(vertex["completed"])
                - datetime.fromisoformat(vertex["started"])
            ).total_seconds() * 1000
        except ValueError, TypeError:
            continue
        if elapsed < 0:
            continue
        record(
            phase,
            elapsed,
            "failed" if vertex.get("error") else "passed",
            cached=bool(vertex.get("cached")),
            overlapping=True,
            reported_by_buildkit=True,
        )


def build(root, key, matched, commit):
    exact_restore(key, matched)
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Build requires the exact source SHA")
    command = [
        "docker",
        "buildx",
        "build",
        "--builder",
        "default",
        "--load",
        "--progress=rawjson",
        "--build-context",
        f"wheels={WHEELS}",
        "--build-arg",
        "BUILDKIT_INLINE_CACHE=1",
        "--build-arg",
        f"WEBSITE_COMMIT={commit}",
        "-f",
        "Dockerfile.web",
        "-t",
        f"chipiron-website:{commit}",
    ]
    if matched:
        proof = verify_layers(LAYERS, key)
        with measure("cache_image_load"):
            subprocess.run(
                ["docker", "image", "load", "--input", str(LAYERS / "image.tar.gz")],
                check=True,
                timeout=180,
            )
        inspected = json.loads(
            subprocess.check_output(
                ["docker", "image", "inspect", proof["image_id"]], text=True, timeout=30
            )
        )[0]
        if (
            inspected["Id"] != proof["image_id"]
            or inspected["Config"]["Labels"]["org.opencontainers.image.revision"]
            != proof["website_commit"]
        ):
            raise ValueError("Loaded cache image identity differs")
        tag = "chipiron-cache:verified-dependencies"
        subprocess.run(["docker", "image", "tag", proof["image_id"], tag], check=True, timeout=30)
        command += ["--cache-from", tag]
    path = root / "work/build-progress.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with measure("container_build"), path.open("w") as log:
            subprocess.run([*command, "."], cwd=root, stderr=log, check=True)
    finally:
        buildkit_timings(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("keys", "wheels", "build", "seed"))
    args = parser.parse_args()
    if args.operation == "keys":
        info = json.loads(
            subprocess.check_output(
                ["docker", "info", "--format", "{{json .}}"], text=True, timeout=30
            )
        )
        buildx = subprocess.check_output(["docker", "buildx", "version"], text=True, timeout=30)
        result = keys(
            ROOT, info, buildx, platform.system(), platform.machine(), platform.python_version()
        )
        result["can_save"] = str(can_save(os.environ)).lower()
        Path("work").mkdir(exist_ok=True)
        Path("work/cache-receipt.json").write_text(json.dumps(result, indent=2) + "\n")
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            for key, value in result.items():
                output.write(f"{key}={value}\n")
    elif args.operation == "wheels":
        exact_restore(os.environ["WHEEL_KEY"], os.environ.get("WHEEL_MATCHED_KEY", ""))
        print(
            f"Verified {verify_wheels(ROOT, WHEELS)} cached wheel files against committed hashes."
        )
    elif args.operation == "seed":
        seed(ROOT, os.environ["LAYER_KEY"], os.environ["GITHUB_SHA"])
    else:
        receipt_path = ROOT / "work/cache-receipt.json"
        receipt = json.loads(receipt_path.read_text())
        receipt.update(
            wheel_restored=bool(os.environ.get("WHEEL_MATCHED_KEY")),
            layer_restored=bool(os.environ.get("LAYER_MATCHED_KEY")),
        )
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
        build(
            ROOT,
            os.environ["LAYER_KEY"],
            os.environ.get("LAYER_MATCHED_KEY", ""),
            os.environ["GITHUB_SHA"],
        )


if __name__ == "__main__":

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    main()
