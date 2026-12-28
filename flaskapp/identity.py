"""Verified package and model identities for operators and players."""

import hashlib
import json
import os
from importlib.metadata import version
from pathlib import Path

ENGINE_VERSION = "0.3.0"
MODEL_DIR = Path(__file__).parent / "models" / "prelu_no_bug"


def verify_model(directory: Path = MODEL_DIR) -> dict:
    try:
        manifest = json.loads((directory / "manifest.json").read_text())
        for name, expected in manifest["files"].items():
            if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected["sha256"]:
                raise RuntimeError(f"Required chess model file failed verification: {name}")
        return manifest
    except (OSError, KeyError, ValueError) as error:
        raise RuntimeError("Required chess model bundle is missing or invalid.") from error


def build_identity() -> dict:
    installed = version("chipiron")
    if installed != ENGINE_VERSION:
        raise RuntimeError(f"Expected released Chipiron {ENGINE_VERSION}; installed {installed}.")
    model = verify_model()
    build_file = Path(__file__).parent / "build-info.json"
    build = json.loads(build_file.read_text()) if build_file.exists() else {}
    return {
        "website_commit": build.get(
            "website_commit", os.environ.get("WEBSITE_COMMIT", "development")
        ),
        "engine_version": installed,
        "engine_release": f"https://github.com/victorgabillon/chipiron/releases/tag/v{installed}",
        "engine_wheel_sha256": "ece7c27059481ccc686c0ed1d28436a36c3108b379b59f66519cf677ed9d2301",
        "revision": os.environ.get("K_REVISION", "local"),
        "model_id": model["id"],
        "tablebases": "disabled; no Syzygy files packaged",
        "backend": "Linux CPU; Python chess boards",
    }
