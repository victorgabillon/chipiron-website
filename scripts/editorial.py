"""Typed editorial preview/publish/restore; local by default, cloud explicitly gated."""

import argparse
import base64
import json
import os
import subprocess
import time
import uuid
from dataclasses import replace
from pathlib import Path
from urllib.request import urlopen

from flaskapp.content_store import AmbiguousWrite, Conflict, GCSStore
from flaskapp.editorial import SCHEMA, Content, canonical, decode, normalize_video, sha256, validate
from scripts.editorial_store import LocalStore

POLICY = "editorial-copy-v1"
PUBLISHER_READ_TIMEOUT = 5
REVIEW_SECONDS = 900
LOCAL_TARGET = {"revision": "local", "image": "local-source", "schema": SCHEMA, "source": "local"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def preview(
    store, target, *, field=None, text=None, video=None, disable=False, restore=None, now=None
):
    """Produce the immutable bytes to review; no write to the published object."""
    now = int(time.time()) if now is None else now
    before = store.get()
    current = validate(before.raw)
    choices = sum((field is not None, video is not None, disable, restore is not None))
    require(choices == 1, "Choose one text edit, video change, disable or restore")
    candidate = current.document()
    if restore is not None:
        candidate = validate(store.get(restore).raw).document()
    elif field is not None:
        require(field in {"learn.intro", "ecosystem.intro"}, "This field is not editable copy")
        candidate["fields"][field] = text
    else:
        candidate["fields"]["encore.youtube_id"] = None if disable else normalize_video(video)
    candidate["publication_id"] = uuid.uuid4().hex
    validate(canonical(candidate))
    require(candidate["fields"] != current.document()["fields"], "No content change")
    require(target["schema"] == SCHEMA, "Serving application does not support this schema")
    return {
        "policy": POLICY,
        "operation": "restore" if restore is not None else "publish",
        "created_at": now,
        "expires_at": now + REVIEW_SECONDS,
        "target": target,
        "expected_generation": before.generation,
        "before_sha256": sha256(before.raw),
        "before": current.document()["fields"],
        "candidate": candidate,
        "restore_generation": restore,
    }


def checked_review(raw, reviewed_hash, *, now=None):
    now = int(time.time()) if now is None else now
    require(sha256(raw) == reviewed_hash, "Review bytes differ from the approved hash")
    plan = decode(raw, 32768)
    require(
        isinstance(plan, dict)
        and set(plan)
        == {
            "policy",
            "operation",
            "created_at",
            "expires_at",
            "target",
            "expected_generation",
            "before_sha256",
            "before",
            "candidate",
            "restore_generation",
        },
        "Unknown review keys",
    )
    require(
        plan["policy"] == POLICY and plan["operation"] in {"publish", "restore"},
        "Unsupported review",
    )
    require(
        type(plan["created_at"]) is int and type(plan["expires_at"]) is int, "Invalid review time"
    )
    require(
        plan["created_at"] <= now <= plan["expires_at"] <= plan["created_at"] + REVIEW_SECONDS,
        "Review expired or has an invalid lifetime; preview and review again",
    )
    require(
        type(plan["expected_generation"]) is int and plan["expected_generation"] > 0,
        "A seeded live generation is required",
    )
    require(
        isinstance(plan["target"], dict) and set(plan["target"]) == set(LOCAL_TARGET),
        "Invalid target",
    )
    require(
        type(plan["target"]["schema"]) is int and plan["target"]["schema"] == SCHEMA,
        "Unsupported app schema",
    )
    validate(canonical(plan["candidate"]))
    return plan


def recheck(store, plan, target):
    require(
        target() == plan["target"], "Serving revision/image/schema/source changed; review again"
    )
    live = store.get()
    if live.generation != plan["expected_generation"] or sha256(live.raw) != plan["before_sha256"]:
        raise Conflict("Live content changed after review")
    require(
        validate(live.raw).document()["fields"] == plan["before"], "Review baseline was altered"
    )
    restore = plan["restore_generation"]
    if plan["operation"] == "restore":
        require(type(restore) is int and restore > 0, "Invalid restore generation")
        require(
            validate(store.get(restore).raw).document()["fields"] == plan["candidate"]["fields"],
            "Restore candidate does not match the retained version",
        )
    else:
        require(restore is None, "Unexpected restore generation")


def publish(
    store,
    raw,
    reviewed_hash,
    target,
    verify,
    *,
    approved=False,
    actor="local",
    workflow="local",
    journal=None,
    now=None,
):
    require(approved, "Explicit copy/source/chapter policy review is required")
    plan = checked_review(raw, reviewed_hash, now=now)
    receipt = {
        "actor": actor,
        "workflow": workflow,
        "time": int(time.time()),
        "review_sha256": reviewed_hash,
        "review": plan,
        "status": "preflight",
    }
    journal = journal or (lambda receipt: None)
    try:
        recheck(store, plan, target)
        checked_review(raw, reviewed_hash, now=now)  # Approval may expire during the reads.
        candidate = canonical(plan["candidate"])
        receipt.update(
            status="write-attempted",
            old_generation=plan["expected_generation"],
            old_sha256=plan["before_sha256"],
            new_sha256=sha256(candidate),
        )
        journal(receipt)  # Durable intent precedes the only write attempt.
        try:
            written = store.put(candidate, plan["expected_generation"])
        except AmbiguousWrite:
            receipt["status"] = "ambiguous"
            journal(receipt)
            live = store.get()
            require(
                live.generation != plan["expected_generation"] and live.raw == candidate,
                "Write unresolved or superseded; preserve receipt and inspect, never retry",
            )
            written = live
            receipt["resolved_ambiguous_write"] = True
        receipt.update(new_generation=written.generation, status="written-unverified")
        journal(receipt)
        require(
            target() == plan["target"], "Application changed after the write; recovery needs review"
        )
        live = store.get()
        require(
            live.generation == written.generation and live.raw == candidate, "Write was superseded"
        )
        receipt["verification"] = verify(written)
        receipt["status"] = "verified"
        return receipt
    except Exception as error:
        receipt["error"] = str(error)
        raise
    finally:
        journal(receipt)


def cloud_target(bucket):
    # Reuse the release controller's resolved-traffic and immutable-image checks.
    from scripts.release import PUBLIC_URL, revision, service, tagged, traffic

    current = service()
    serving = traffic(current)
    require(
        tagged(current) is None and len(serving) == 1,
        "Finish the active app preview before content publication",
    )
    name = next(iter(serving))
    image = revision(name)["digest"]
    with urlopen(PUBLIC_URL + "/version", timeout=5) as response:
        identity = json.load(response)
    require(identity.get("revision") == name, "Public revision differs from control plane")
    require(
        identity.get("editorial_schema") == SCHEMA,
        "Legacy/incompatible app; content publication refused",
    )
    require(
        identity.get("editorial_source") == sha256(bucket.encode()),
        "Serving app uses a different content source",
    )
    return {"revision": name, "image": image, "schema": SCHEMA, "source": sha256(bucket.encode())}


def verify_public(written):
    from scripts.release import PUBLIC_URL

    # One scheduled check after the full healthy cache window; no publishing retry.
    time.sleep(14)
    content = validate(written.raw)
    results = {}
    for path in ("/about", "/ecosystem"):
        with urlopen(PUBLIC_URL + path, timeout=5) as response:
            body = response.read(256 * 1024).decode()
            headers = response.headers
        require(
            headers.get("X-Content-Generation") == str(written.generation),
            "Content generation not visible",
        )
        require(
            headers.get("X-Content-SHA256") == content.digest
            and headers.get("X-Content-State") == "fresh",
            "Public content is stale or rejected",
        )
        if path == "/ecosystem":
            require(
                (f'data-video="{content.video}"' in body)
                if content.video
                else "<dialog" not in body,
                "Public film mismatch",
            )
        results[path] = {"generation": written.generation, "sha256": content.digest}
    return results


def save(path, value):
    Path(path).write_bytes(canonical(value) + b"\n")


def _workflow():
    require(
        os.environ.get("GITHUB_REF") == "refs/heads/main"
        and os.environ.get("GITHUB_REF_PROTECTED") == "true"
        and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.environ.get("WEBSITE_EDITORIAL_ENABLED") == "true",
        "Protected manual main dispatch required",
    )
    operation = os.environ["EDITORIAL_OPERATION"]
    require(operation in {"preview", "publish", "restore"}, "Invalid operation")
    encoded = os.environ["EDITORIAL_REVIEW"]
    require(len(encoded) <= 44000, "Review exceeds input limit")
    raw = base64.b64decode(encoded, validate=True)
    reviewed_hash = os.environ["EDITORIAL_REVIEW_HASH"]
    plan = checked_review(raw, reviewed_hash)
    save(
        "work/editorial-receipt.json",
        {
            "status": "preflight",
            "review_sha256": reviewed_hash,
            "review": plan,
            "actor": os.environ["GITHUB_ACTOR"],
            "workflow": f"{os.environ['GITHUB_RUN_ID']}/{os.environ['GITHUB_RUN_ATTEMPT']}",
        },
    )
    bucket = os.environ["CONTENT_BUCKET"]
    store = GCSStore(
        bucket,
        token=os.environ["CLOUDSDK_AUTH_ACCESS_TOKEN"],
        read_timeout=PUBLISHER_READ_TIMEOUT,
    )

    def target():
        return cloud_target(bucket)

    if operation == "preview":
        recheck(store, plan, target)
        save(
            "work/editorial-receipt.json",
            {"status": "preview-only", "review_sha256": reviewed_hash, "review": plan},
        )
        return
    require(plan["operation"] == operation, "Dispatch operation differs from approved plan")
    publish(
        store,
        raw,
        reviewed_hash,
        target,
        verify_public,
        approved=os.environ.get("EDITORIAL_POLICY_REVIEWED") == "true",
        actor=os.environ["GITHUB_ACTOR"],
        workflow=f"{os.environ['GITHUB_RUN_ID']}/{os.environ['GITHUB_RUN_ATTEMPT']}",
        journal=lambda value: save("work/editorial-receipt.json", value),
    )


def workflow():
    path = Path("work/editorial-receipt.json")
    try:
        _workflow()
    except Exception as error:
        receipt = (
            json.loads(path.read_bytes())
            if path.exists()
            else {
                "status": "preflight-rejected",
                "actor": os.environ.get("GITHUB_ACTOR"),
                "workflow": os.environ.get("GITHUB_RUN_ID"),
                "review_sha256": os.environ.get("EDITORIAL_REVIEW_HASH"),
                "review_input_base64": os.environ.get("EDITORIAL_REVIEW", "")[:44000],
            }
        )
        receipt["error"] = str(error)
        save(path, receipt)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("seed", "preview", "publish", "dispatch", "workflow"))
    parser.add_argument("--store", type=Path)
    parser.add_argument(
        "--bucket", help="Read-only cloud preview with an existing short-lived token"
    )
    parser.add_argument("--field", choices=("learn.intro", "ecosystem.intro"))
    parser.add_argument("--text-file", type=Path)
    parser.add_argument("--video")
    parser.add_argument("--disable", action="store_true")
    parser.add_argument("--restore", type=int)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--reviewed-hash")
    parser.add_argument("--approved", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.operation == "dispatch":
        require(
            args.review and args.reviewed_hash and args.approved,
            "Review bytes/hash and --approved are required",
        )
        raw = args.review.read_bytes()
        plan = checked_review(raw, args.reviewed_hash)
        require(
            plan["target"]["source"] != "local", "A local review cannot be published to production"
        )
        inputs = {
            "operation": plan["operation"],
            "review": base64.b64encode(raw).decode(),
            "reviewed_hash": args.reviewed_hash,
            "policy_reviewed": "true",
        }
        subprocess.run(
            [
                "gh",
                "workflow",
                "run",
                "editorial.yml",
                "--repo",
                "victorgabillon/chipiron-website",
                "--ref",
                "main",
                "--json",
            ],
            input=json.dumps(inputs),
            text=True,
            check=True,
            timeout=15,
        )
        return
    if args.operation == "workflow":
        Path("work").mkdir(exist_ok=True)
        workflow()
        return
    require(bool(args.store) != bool(args.bucket), "Choose one local --store or read-only --bucket")
    require(
        not args.bucket or args.operation == "preview",
        "Cloud writes require the protected workflow",
    )
    store = (
        GCSStore(
            args.bucket,
            token=os.environ["CLOUDSDK_AUTH_ACCESS_TOKEN"],
            read_timeout=PUBLISHER_READ_TIMEOUT,
        )
        if args.bucket
        else LocalStore(args.store)
    )
    if args.operation == "seed":
        require(bool(args.video) != args.disable, "Seed an explicitly approved film or --disable")
        content = replace(Content(), video=normalize_video(args.video) if args.video else None)
        print(
            json.dumps(
                {"generation": store.put(content.raw, 0).generation, "sha256": content.digest}
            )
        )
    elif args.operation == "preview":
        require(args.out is not None, "Choose --out for the immutable review")
        plan = preview(
            store,
            cloud_target(args.bucket) if args.bucket else LOCAL_TARGET,
            field=args.field,
            text=args.text_file.read_text() if args.text_file else None,
            video=args.video,
            disable=args.disable,
            restore=args.restore,
        )
        save(args.out, plan)
        print(
            json.dumps(
                {
                    "review": str(args.out),
                    "sha256": sha256(args.out.read_bytes()),
                    "diff": {
                        field: {"before": plan["before"][field], "after": value}
                        for field, value in plan["candidate"]["fields"].items()
                        if plan["before"][field] != value
                    },
                }
            )
        )
    else:
        require(
            args.review and args.reviewed_hash and args.out,
            "Specify --review, --reviewed-hash and --out",
        )
        result = publish(
            store,
            args.review.read_bytes(),
            args.reviewed_hash,
            lambda: LOCAL_TARGET,
            lambda written: {"local_store_only": written.generation},
            approved=args.approved,
            journal=lambda receipt: save(args.out, receipt),
        )
        print(
            json.dumps(
                {
                    "status": result["status"],
                    "generation": result["new_generation"],
                    "receipt": str(args.out),
                }
            )
        )


if __name__ == "__main__":
    main()
