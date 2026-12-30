"""Tiny Docker-save fixtures exercise image identity and archive refusal boundaries."""

import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from compression import zstd
from pathlib import Path

import pytest

from scripts import check_image_archive
from scripts.check_image_archive import verify_archive

COMMIT = "a" * 40


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def tar_bytes(entries):
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w") as archive:
        for name, body in entries:
            member = tarfile.TarInfo(name)
            if body is None:
                member.type = tarfile.SYMTYPE
                member.linkname = "manifest.json"
                archive.addfile(member)
            else:
                member.size = len(body)
                archive.addfile(member, io.BytesIO(body))
    return result.getvalue()


def image_entries(layout="classic", compression=None, inline_cache=False):
    layers = [tar_bytes([("first.txt", b"first")]), tar_bytes([("second.txt", b"second")])]
    config = json.dumps(
        {
            **({"moby.buildkit.cache.v0": "fixture-inline-metadata"} if inline_cache else {}),
            "config": {"Labels": {"org.opencontainers.image.revision": COMMIT}},
            "rootfs": {"type": "layers", "diff_ids": [f"sha256:{sha256(x)}" for x in layers]},
        }
    ).encode()
    image_id = sha256(config)
    config_path = f"{image_id}.json" if layout == "classic" else f"blobs/sha256/{image_id}"
    if compression == "gzip":
        layers = [gzip.compress(layer, mtime=0) for layer in layers]
    elif compression == "zstd":
        layers = [zstd.compress(layer) for layer in layers]
    layer_paths = [
        f"{index}/layer.tar" if layout == "classic" else f"blobs/sha256/{sha256(layer)}"
        for index, layer in enumerate(layers)
    ]
    manifest = [{"Config": config_path, "RepoTags": ["test:latest"], "Layers": layer_paths}]
    entries = [(config_path, config), *zip(layer_paths, layers, strict=True)]
    entries.append(("manifest.json", json.dumps(manifest).encode()))
    if layout == "blobs":
        oci_manifest = json.dumps(
            {
                "schemaVersion": 2,
                "config": {"digest": f"sha256:{image_id}"},
                "layers": [{"digest": f"sha256:{sha256(layer)}"} for layer in layers],
            }
        ).encode()
        entries.extend(
            [
                (f"blobs/sha256/{sha256(oci_manifest)}", oci_manifest),
                (
                    "index.json",
                    json.dumps(
                        {
                            "schemaVersion": 2,
                            "manifests": [{"digest": f"sha256:{sha256(oci_manifest)}"}],
                        }
                    ).encode(),
                ),
            ]
        )
    return entries, {"image_id": f"sha256:{image_id}", "website_commit": COMMIT}


def write_fixture(tmp_path, entries, receipt):
    archive = tmp_path / "image.tar.gz"
    archive.write_bytes(gzip.compress(tar_bytes(entries), mtime=0))
    checksum = tmp_path / "image.tar.gz.sha256"
    checksum.write_text(f"{sha256(archive.read_bytes())}  work/image.tar.gz\n")
    receipt_path = tmp_path / "container-receipt.json"
    receipt_path.write_text(json.dumps(receipt))
    return archive, checksum, receipt_path


def test_cache_opt_in_requires_metadata_but_old_release_images_remain_valid(tmp_path):
    entries, receipt = image_entries()
    paths = write_fixture(tmp_path, entries, receipt)
    assert verify_archive(*paths)["status"] == "passed"
    with pytest.raises(ValueError, match="inline build cache"):
        verify_archive(*paths, require_inline_cache=True)
    entries, receipt = image_entries(inline_cache=True)
    paths = write_fixture(tmp_path, entries, receipt)
    assert verify_archive(*paths, require_inline_cache=True)["status"] == "passed"


@pytest.mark.parametrize(
    ("layout", "compression"),
    [("classic", None), ("blobs", None), ("blobs", "gzip"), ("blobs", "zstd")],
)
def test_archive_matches_tested_image_without_extraction(
    tmp_path, layout, compression, monkeypatch
):
    def forbid_extraction(*_args, **_kwargs):
        pytest.fail("Image verification must never extract members to disk")

    monkeypatch.setattr(tarfile.TarFile, "extract", forbid_extraction)
    monkeypatch.setattr(tarfile.TarFile, "extractall", forbid_extraction)
    # Each fixture layer exceeds this buffer, including compressed blobs whose
    # stored size is smaller: exercise streaming without retaining layer bytes.
    monkeypatch.setattr(check_image_archive, "CHUNK_SIZE", 1024)
    entries, receipt = image_entries(layout, compression)
    paths = write_fixture(tmp_path, entries, receipt)
    result = verify_archive(*paths)
    assert result == {
        "status": "passed",
        "archive_sha256": sha256(paths[0].read_bytes()),
        "archive_size_bytes": paths[0].stat().st_size,
        **receipt,
        "verified_layers": 2,
    }
    assert len(list(tmp_path.iterdir())) == 3


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ("duplicate", "Duplicate archive member"),
        ("traversal", "Unsafe archive member path"),
        ("absolute", "Unsafe archive member path"),
        ("symlink", "Unsupported archive member type"),
        ("missing-layer", "Layer content mismatch"),
        ("corrupt-layer", "Layer content mismatch"),
        ("missing-config", "Tested image config mismatch"),
        ("stale-image", "Tested image config mismatch"),
        ("stale-commit", "Website revision label mismatch"),
        ("extra-image", "Expected exactly one image"),
        ("duplicate-layer", "Duplicate manifest layers"),
    ],
)
def test_refuse_untrusted_or_stale_image(tmp_path, failure, message):
    entries, receipt = image_entries()
    if failure == "duplicate":
        entries.append(entries[0])
    elif failure in ("traversal", "absolute", "symlink"):
        entries.append(
            (
                {"traversal": "../escape", "absolute": "/escape", "symlink": "link"}[failure],
                None if failure == "symlink" else b"bad",
            )
        )
    elif failure == "missing-layer":
        entries = [(name, body) for name, body in entries if name != "1/layer.tar"]
    elif failure == "corrupt-layer":
        entries = [(name, b"corrupt" if name == "1/layer.tar" else body) for name, body in entries]
    elif failure == "missing-config":
        entries.pop(0)
    elif failure == "stale-image":
        receipt["image_id"] = "sha256:" + "b" * 64
    elif failure == "stale-commit":
        receipt["website_commit"] = "b" * 40
    else:
        manifest = json.loads(entries[-1][1])
        if failure == "extra-image":
            manifest.append(manifest[0])
        else:
            manifest[0]["Layers"].append(manifest[0]["Layers"][0])
        entries[-1] = "manifest.json", json.dumps(manifest).encode()
    with pytest.raises(ValueError, match=message):
        verify_archive(*write_fixture(tmp_path, entries, receipt))


def test_refuse_extra_oci_image(tmp_path):
    entries, receipt = image_entries("blobs")
    index = json.loads(entries[-1][1])
    index["manifests"].append(index["manifests"][0])
    entries[-1] = "index.json", json.dumps(index).encode()
    with pytest.raises(ValueError, match="Extra OCI images"):
        verify_archive(*write_fixture(tmp_path, entries, receipt))


def test_cli_refuses_corrupt_archive_with_json_failure(tmp_path):
    entries, receipt = image_entries()
    paths = write_fixture(tmp_path, entries, receipt)
    paths[0].write_bytes(paths[0].read_bytes() + b"corrupt")
    script = Path(__file__).resolve().parents[1] / "scripts" / "check_image_archive.py"
    result = subprocess.run(
        [sys.executable, str(script), *map(str, paths)],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout) == {
        "status": "failed",
        "error": "Compressed archive checksum mismatch",
    }


@pytest.mark.parametrize("bad_checksum", ["0" * 64 + "  another.tar.gz\n", "not sha256sum\n"])
def test_refuse_checksum_not_bound_to_archive(tmp_path, bad_checksum):
    entries, receipt = image_entries()
    paths = write_fixture(tmp_path, entries, receipt)
    paths[1].write_text(bad_checksum)
    with pytest.raises(ValueError, match="Checksum filename mismatch|Expected one sha256sum entry"):
        verify_archive(*paths)
