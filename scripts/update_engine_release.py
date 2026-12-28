"""Complete a published Chipiron update proposal; never merge or deploy it."""

import argparse
import json
import re
import subprocess
import urllib.request
from pathlib import Path

from scripts.check_image_archive import require


def published_wheel(version, metadata):
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), "Use a stable published version")
    require(
        metadata["info"]["name"].lower() == "chipiron" and metadata["info"]["version"] == version,
        "Official release metadata mismatch",
    )
    wheels = [
        item
        for item in metadata["urls"]
        if item["packagetype"] == "bdist_wheel"
        and item["filename"].endswith("-py3-none-any.whl")
        and not item["yanked"]
    ]
    require(
        len(wheels) == 1,
        "Expected one published universal wheel; review a changed packaging contract",
    )
    wheel = wheels[0]
    require(
        wheel["url"].startswith("https://files.pythonhosted.org/"), "Non-official distribution host"
    )
    require(
        re.fullmatch(r"[a-f0-9]{64}", wheel["digests"]["sha256"]), "Invalid official wheel hash"
    )
    return wheel


def update(version, metadata, root):
    wheel = published_wheel(version, metadata)
    require(
        subprocess.check_output(["uv", "--version"], text=True).split()[:2] == ["uv", "0.11.29"],
        "Use the documented uv 0.11.29 resolver",
    )
    identity = root / "flaskapp/identity.py"
    text = identity.read_text()
    old = re.search(r'ENGINE_VERSION = "([^"]+)"', text)[1]
    require(
        tuple(map(int, version.split("."))) > tuple(map(int, old.split("."))),
        "Release must be newer",
    )
    manifest = root / "pyproject.toml"
    before = manifest.read_text()
    match = re.search(r'"chipiron==([^\"]+)"', before)
    require(match and match[1] in (old, version), "Unexpected manifest pin")
    manifest.write_text(before[: match.start(1)] + version + before[match.end(1) :])
    text = text.replace(f'ENGINE_VERSION = "{old}"', f'ENGINE_VERSION = "{version}"')
    text, count = re.subn(
        r'("engine_wheel_sha256": ")[a-f0-9]{64}("),',
        lambda m: m[1] + wheel["digests"]["sha256"] + m[2] + ",",
        text,
    )
    require(count == 1, "Identity hash location changed; review before updating")
    identity.write_text(text)
    for development in (False, True):
        target = "requirements-dev.lock" if development else "requirements.lock"
        extras = ["--extra", "test", "--extra", "lint"] if development else []
        subprocess.run(
            [
                "uv",
                "pip",
                "compile",
                "pyproject.toml",
                *extras,
                "--python-version",
                "3.14.6",
                "--python-platform",
                "x86_64-manylinux_2_28",
                "--extra-index-url",
                "https://download.pytorch.org/whl/cpu",
                "--index-strategy",
                "unsafe-best-match",
                "--only-binary",
                ":all:",
                "--generate-hashes",
                "-o",
                target,
            ],
            cwd=root,
            check=True,
            timeout=180,
        )
        lock = root / target
        content = lock.read_text()
        require("nvidia-" not in content.lower(), "Unexpected GPU packages")
        if "--only-binary :all:" not in content:
            content = "--only-binary :all:\n" + content
        if "\n--extra-index-url https://download.pytorch.org/whl/cpu\n" not in content:
            content = "--extra-index-url https://download.pytorch.org/whl/cpu\n" + content
        lock.write_text(content)
    print(
        "Proposal updated. Review release notes, model/API compatibility, dependency origins and sizes; run consumer CI. No install, merge or deployment performed."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Resolve/update files under an approved download allowance",
    )
    args = parser.parse_args()
    require(re.fullmatch(r"\d+\.\d+\.\d+", args.version), "Use a stable release")
    with urllib.request.urlopen(
        f"https://pypi.org/pypi/chipiron/{args.version}/json", timeout=20
    ) as response:
        metadata = json.load(response)
    wheel = published_wheel(args.version, metadata)
    if args.apply:
        update(args.version, metadata, Path(__file__).resolve().parents[1])
    else:
        print(
            json.dumps(
                {key: wheel[key] for key in ("filename", "size", "digests", "url")}, indent=2
            )
        )
