"""Verify a saved Docker image against its checksum and completed container receipt."""

import argparse
import gzip
import hashlib
import json
import re
import sys
import tarfile
import zlib
from compression import zstd
from pathlib import Path

CHUNK_SIZE = 1024 * 1024
SHA256 = re.compile(r"sha256:[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_path(name):
    require(isinstance(name, str) and name, "Missing archive member path")
    require("\\" not in name and "\0" not in name, "Unsafe archive member path")
    path = name.removesuffix("/")
    require(
        all(part not in ("", ".", "..") for part in path.split("/")) and ":" not in path,
        f"Unsafe archive member path: {name!r}",
    )
    return path


class DigestReader:
    """Hash stored bytes while a decompressor reads the member sequentially."""

    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size=-1):
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def read_member(stream, retain):
    prefix = stream.peek(4)[:4]
    raw = DigestReader(stream)
    if prefix.startswith(b"\x1f\x8b"):
        retain = False
        content = gzip.GzipFile(fileobj=raw)
    elif prefix == b"\x28\xb5\x2f\xfd":
        retain = False
        content = zstd.ZstdFile(raw)
    else:
        content = raw
    digest = hashlib.sha256()
    body = bytearray()
    while chunk := content.read(CHUNK_SIZE):
        digest.update(chunk)
        if retain:
            require(len(body) + len(chunk) <= CHUNK_SIZE, "Oversized image metadata")
            body.extend(chunk)
    return raw.digest.hexdigest(), digest.hexdigest(), bytes(body)


def read_archive(path):
    stored_hashes, layer_hashes, metadata, names = {}, {}, {}, set()
    retained = 0
    with gzip.open(path, "rb") as compressed:
        # Skipping zero padding also inspects any appended members, rather than
        # accepting a second hidden archive after the first end-of-archive block.
        with tarfile.open(fileobj=compressed, mode="r|", ignore_zeros=True) as archive:
            for member in archive:
                name = safe_path(member.name)
                require(name not in names, f"Duplicate archive member: {name}")
                names.add(name)
                require(len(names) <= 10000, "Too many archive members")
                if member.isdir():
                    continue
                require(member.isfile(), f"Unsupported archive member type: {name}")
                retain = member.size <= CHUNK_SIZE and (
                    name.endswith(".json") or name.startswith("blobs/sha256/")
                )
                stream = archive.extractfile(member)
                require(stream is not None, f"Unreadable archive member: {name}")
                with stream:
                    stored, uncompressed, body = read_member(stream, retain)
                stored_hashes[name] = stored
                layer_hashes[name] = uncompressed
                if retain:
                    retained += len(body)
                    require(retained <= 16 * CHUNK_SIZE, "Too much image metadata")
                    metadata[name] = body
    return stored_hashes, layer_hashes, metadata


def json_member(metadata, name):
    require(name in metadata, f"Missing or oversized metadata member: {name}")
    try:
        return json.loads(metadata[name])
    except (ValueError, UnicodeError) as error:
        raise ValueError(f"Invalid JSON member: {name}") from error


def verify_oci_index(metadata, stored_hashes, config_digest, layers):
    """Current Docker saves can also describe the same image through an OCI index."""
    document = json_member(metadata, "index.json")
    require(isinstance(document, dict), "Invalid OCI index")
    visited = set()
    while "manifests" in document:
        descriptors = document["manifests"]
        require(isinstance(descriptors, list) and len(descriptors) == 1, "Extra OCI images")
        descriptor = descriptors[0]
        require(isinstance(descriptor, dict), "Invalid OCI descriptor")
        digest = descriptor.get("digest", "")
        require(isinstance(digest, str) and SHA256.fullmatch(digest), "Invalid OCI manifest digest")
        name = f"blobs/sha256/{digest[7:]}"
        require(name not in visited, "Cyclic OCI manifest reference")
        visited.add(name)
        require(stored_hashes.get(name) == digest[7:], "OCI manifest digest mismatch")
        document = json_member(metadata, name)
        require(isinstance(document, dict), "Invalid OCI manifest")
    require(document.get("config", {}).get("digest") == config_digest, "OCI config mismatch")
    descriptors = document.get("layers", [])
    require(
        isinstance(descriptors, list)
        and [entry.get("digest") for entry in descriptors]
        == [f"sha256:{stored_hashes[name]}" for name in layers],
        "OCI layers differ from the Docker manifest",
    )


def verify_archive(archive_path, checksum_path, receipt_path, *, require_inline_cache=False):
    archive_path, checksum_path, receipt_path = map(
        Path, (archive_path, checksum_path, receipt_path)
    )
    require(checksum_path.stat().st_size <= 4096, "Oversized checksum file")
    checksum = re.fullmatch(r"([0-9a-f]{64}) [ *]([^\n]+)\n?", checksum_path.read_text())
    require(checksum is not None, "Expected one sha256sum entry")
    expected_hash, filename = checksum.groups()
    require(safe_path(filename).split("/")[-1] == archive_path.name, "Checksum filename mismatch")
    digest = hashlib.sha256()
    with archive_path.open("rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            digest.update(chunk)
    require(digest.hexdigest() == expected_hash, "Compressed archive checksum mismatch")

    require(receipt_path.stat().st_size <= CHUNK_SIZE, "Oversized container receipt")
    receipt = json.loads(receipt_path.read_text())
    require(isinstance(receipt, dict), "Invalid container receipt")
    image_id, commit = receipt.get("image_id", ""), receipt.get("website_commit", "")
    require(isinstance(image_id, str) and SHA256.fullmatch(image_id), "Invalid tested image ID")
    require(isinstance(commit, str) and COMMIT.fullmatch(commit), "Invalid website commit")
    stored_hashes, layer_hashes, metadata = read_archive(archive_path)
    manifest = json_member(metadata, "manifest.json")
    require(isinstance(manifest, list) and len(manifest) == 1, "Expected exactly one image")
    entry = manifest[0]
    require(isinstance(entry, dict), "Invalid Docker manifest")
    config_path = safe_path(entry.get("Config", ""))
    require(stored_hashes.get(config_path) == image_id[7:], "Tested image config mismatch")
    config = json_member(metadata, config_path)
    require(isinstance(config, dict), "Invalid image config")
    if require_inline_cache:
        require(bool(config.get("moby.buildkit.cache.v0")), "Missing inline build cache")
    require(
        config.get("config", {}).get("Labels", {}).get("org.opencontainers.image.revision")
        == commit,
        "Website revision label mismatch",
    )
    layers = entry.get("Layers")
    require(isinstance(layers, list) and layers, "Missing image layers")
    layers = [safe_path(name) for name in layers]
    require(len(set(layers)) == len(layers), "Duplicate manifest layers")
    rootfs = config.get("rootfs", {})
    diff_ids = rootfs.get("diff_ids", [])
    require(rootfs.get("type") == "layers" and len(diff_ids) == len(layers), "Layer count mismatch")
    for name, diff_id in zip(layers, diff_ids, strict=True):
        require(isinstance(diff_id, str) and SHA256.fullmatch(diff_id), "Invalid layer diff ID")
        require(layer_hashes.get(name) == diff_id[7:], f"Layer content mismatch: {name}")
    if "index.json" in stored_hashes:
        verify_oci_index(metadata, stored_hashes, image_id, layers)
    return {
        "status": "passed",
        "archive_sha256": expected_hash,
        "archive_size_bytes": archive_path.stat().st_size,
        "image_id": image_id,
        "website_commit": commit,
        "verified_layers": len(layers),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-inline-cache", action="store_true")
    parser.add_argument("archive", type=Path)
    parser.add_argument("checksum", type=Path)
    parser.add_argument("container_receipt", type=Path)
    args = parser.parse_args()
    try:
        result = verify_archive(
            args.archive,
            args.checksum,
            args.container_receipt,
            require_inline_cache=args.require_inline_cache,
        )
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        EOFError,
        tarfile.TarError,
        zlib.error,
        zstd.ZstdError,
    ) as error:
        print(json.dumps({"status": "failed", "error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
