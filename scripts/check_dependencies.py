"""Catch manifest, lock and recorded engine identity drift before an update merges."""

import hashlib
import importlib.metadata
import re
import tomllib
from pathlib import Path

from packaging.requirements import Requirement

from flaskapp.identity import ENGINE_VERSION, build_identity


def engine_hashes(lock, version):
    entry = re.search(rf"(?ms)^chipiron=={re.escape(version)}\b(.*?)(?=^\S|\Z)", lock)
    return set(re.findall(r"--hash=sha256:([a-f0-9]{64})", entry[1])) if entry else set()


def main():
    root = Path(__file__).resolve().parents[1]
    metadata = tomllib.loads((root / "pyproject.toml").read_text())
    for text in metadata["project"]["dependencies"]:
        dependency = Requirement(text)
        installed = importlib.metadata.version(dependency.name)
        assert installed in dependency.specifier, (text, installed)
    lock = (root / "requirements.lock").read_text()
    assert build_identity()["engine_wheel_sha256"] in engine_hashes(lock, ENGINE_VERSION)
    assert "nvidia-" not in lock.lower()
    print(
        f"Manifest/installed engine/hash agree; lock SHA256 {hashlib.sha256(lock.encode()).hexdigest()}"
    )


if __name__ == "__main__":
    main()
