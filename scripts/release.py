"""One manual release workflow: preview a tested image, promote it, or roll back."""

import argparse
import hashlib
import json
import os
import re
import signal
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from scripts.check_image_archive import require
from scripts.phase_timings import measure
from scripts.release_evidence import DIGEST, SHA, command, github_guard, prepare, record_release

PROJECT = "chipironchess"
REGION = "europe-west1"
SERVICE = "chipiron"
REGISTRY = f"{REGION}-docker.pkg.dev/{PROJECT}/cloud-run-source-deploy/chipiron"
PUBLIC_URL = "https://chipiron-759534873716.europe-west1.run.app"
TAG = "w-preview"
SUPERVISOR = "website-preview-supervisor"
REVISION = re.compile(r"chipiron-[a-z0-9-]+\Z")
IDENTITY_KEYS = (
    "website_commit",
    "engine_version",
    "engine_wheel_sha256",
    "model_id",
    "tablebases",
    "backend",
)


def cloud(*args):
    return json.loads(
        command(
            "gcloud",
            "run",
            *args,
            f"--project={PROJECT}",
            f"--region={REGION}",
            "--format=json",
            "--quiet",
            # Cloud Run image import can exceed the ordinary control-plane wait.
            timeout=300 if args[0] == "deploy" else 120,
        )
        or "null"
    )


def service():
    return cloud("services", "describe", SERVICE)


def traffic(document):
    """Use resolved status: desired latestRevision can silently change meaning."""
    result = {}
    for entry in document["status"]["traffic"]:
        percent = entry.get("percent", 0)
        if percent:
            name = entry.get("revisionName", "")
            require(REVISION.fullmatch(name), "Unresolved serving revision")
            result[name] = result.get(name, 0) + percent
    require(sum(result.values()) == 100, "Unresolved traffic allocation")
    return result


def tagged(document):
    matches = [entry for entry in document["status"]["traffic"] if entry.get("tag") == TAG]
    require(len(matches) <= 1, "Ambiguous preview tag")
    return matches[0] if matches else None


def revision(name, expected=None, *, encore_id=None):
    require(REVISION.fullmatch(name), "Invalid revision")
    document = cloud("revisions", "describe", name)
    digest = document["status"]["imageDigest"]
    require(
        digest.startswith(REGISTRY + "@") and DIGEST.fullmatch(digest.split("@")[-1]),
        "Revision is outside the approved image repository",
    )
    require(
        any(
            x.get("type") == "Ready" and x.get("status") == "True"
            for x in document["status"]["conditions"]
        ),
        "Revision is not ready",
    )
    if expected:
        require(digest == expected, "Revision image digest mismatch")
    if encore_id is not None:
        film = [
            item
            for item in document["spec"]["containers"][0].get("env", [])
            if item.get("name") == "ENCORE_YOUTUBE_ID"
        ]
        require(
            (not film and encore_id == "")
            or (
                len(film) == 1
                and film[0].get("value", "") == encore_id
                and "valueFrom" not in film[0]
            ),
            "Revision film configuration mismatch",
        )
    return {"revision": name, "digest": digest}


def wait_traffic(expected):
    deadline = time.monotonic() + 60
    while True:
        current = service()
        if traffic(current) == expected:
            return current
        require(time.monotonic() < deadline, "Traffic failed to converge in 60 seconds")
        time.sleep(3)


def switch_traffic(name, *, remove_tag=False):
    require(REVISION.fullmatch(name), "Invalid traffic target")
    flags = [f"--to-revisions={name}=100"]
    if remove_tag:
        flags.append(f"--remove-tags={TAG}")
    cloud("services", "update-traffic", SERVICE, *flags)
    return wait_traffic({name: 100})


def probe(url, identity, name):
    require(url.startswith("https://") and url.endswith(".run.app"), "Unexpected probe URL")
    result = json.loads(
        command(
            sys.executable,
            "scripts/check_service.py",
            url,
            identity["website_commit"],
            "--engine-version",
            identity["engine_version"],
            "--cloud-concurrent",
            timeout=90,
        )
    )
    actual = result["identity"]
    require(
        all(actual.get(key) == identity[key] for key in IDENTITY_KEYS), "Live identity mismatch"
    )
    require(actual["revision"] == name, "Probe reached a different revision")
    require_editorial_identity(actual)
    return result


def require_editorial_identity(identity):
    """After migration, a legacy app cannot silently roll back published content."""
    bucket = os.environ.get("WEBSITE_EDITORIAL_BUCKET", "")
    if bucket:
        require(
            identity.get("editorial_schema") == 1
            and identity.get("editorial_source") == hashlib.sha256(bucket.encode()).hexdigest(),
            "Editorial source/schema incompatible; legacy rollback requires an explicit migration plan",
        )


def wait_preview_route(url, identity, name):
    """Cloud Run can report a routed tag before its public edge accepts requests."""
    require(url.startswith("https://") and url.endswith(".run.app"), "Unexpected preview URL")
    started = time.monotonic()
    deadline = started + 120
    while True:
        require(time.monotonic() < deadline, "Preview route did not become ready in 120 seconds")
        try:
            # Cloud Run reserves some z-ending paths, including /healthz.
            # /version is served only after package/model verification at startup.
            with urllib.request.urlopen(url + "/version", timeout=10) as response:
                actual = json.load(response)
            require(
                all(actual.get(key) == identity[key] for key in IDENTITY_KEYS)
                and actual.get("revision") == name,
                "Live preview identity mismatch",
            )
            return {"ready_ms": round((time.monotonic() - started) * 1000, 2)}
        except urllib.error.HTTPError as error:
            if error.code not in (404, 502, 503, 504):
                raise
        except urllib.error.URLError, TimeoutError:
            pass
        time.sleep(min(5, max(0, deadline - time.monotonic())))


def legacy_probe():
    # No claim about the legacy engine: its released package/API is not established.
    with urllib.request.urlopen(PUBLIC_URL, timeout=25) as response:
        require(response.status == 200 and response.read(1024), "Legacy page unavailable")
    return {"scope": "legacy page only; engine identity and legal replies are unqualified"}


def snapshot():
    current = service()
    ordinary = traffic(current)
    require(len(ordinary) == 1, "This operator flow expects one production revision at 100%")
    require(tagged(current) is None, "A preview already exists; review/retire it explicitly first")
    baseline = revision(next(iter(ordinary)))
    baseline["traffic"] = ordinary
    try:
        with urllib.request.urlopen(PUBLIC_URL + "/version", timeout=25) as response:
            identity = json.load(response)
        require(identity["revision"] == baseline["revision"], "Baseline identity drift")
        require(SHA.fullmatch(identity["website_commit"]), "Invalid baseline commit")
        require(all(key in identity for key in IDENTITY_KEYS), "Incomplete baseline identity")
        baseline["identity"] = identity
    except urllib.error.HTTPError as error:
        require(error.code == 404, "Baseline identity endpoint failed")
        baseline["legacy_probe"] = legacy_probe()
    return baseline


def published_image(data, directory):
    with measure("docker_load"):
        command(
            "docker", "image", "load", "--input", str(directory / "image/image.tar.gz"), timeout=180
        )
    inspected = json.loads(command("docker", "image", "inspect", data["image_id"]))[0]
    require(inspected["Id"] == data["image_id"], "Loaded image differs from tested image")
    require(
        inspected["Config"]["Labels"]["org.opencontainers.image.revision"]
        == data["website_commit"],
        "Loaded source identity differs",
    )
    tag = f"{REGISTRY}:ci-{data['source_run']}-{data['run_id']}-{data['run_attempt']}"
    command("docker", "image", "tag", data["image_id"], tag)
    with measure("registry_push"):
        command("docker", "image", "push", tag, timeout=240)
    raw = command("docker", "buildx", "imagetools", "inspect", "--raw", tag)
    manifest = json.loads(raw)
    require(
        manifest.get("config", {}).get("digest") == data["image_id"],
        "Registry manifest does not reference the tested image config",
    )
    # Ask the registry for the canonical digest, then verify the immutable manifest again.
    description = json.loads(
        command(
            "gcloud",
            "artifacts",
            "docker",
            "images",
            "describe",
            tag,
            f"--project={PROJECT}",
            "--format=json",
        )
    )
    digest = description["image_summary"]["digest"]
    require(DIGEST.fullmatch(digest), "Invalid registry digest")
    image = REGISTRY + "@" + digest
    immutable = json.loads(command("docker", "buildx", "imagetools", "inspect", "--raw", image))
    require(immutable == manifest, "Published tag changed during verification")
    return image


def verify_preview(data, current):
    require(traffic(current) == data["baseline"]["traffic"], "Production changed since preview")
    tag = tagged(current)
    require(tag and tag["revisionName"] == data["candidate"]["revision"], "Preview tag changed")
    require(tag["url"] == data["preview_url"], "Preview URL changed")
    revision(
        data["candidate"]["revision"],
        data["candidate"]["digest"],
        encore_id=data.get("encore_youtube_id"),
    )


def arm_supervisor(data):
    """Start durable expiry before making the public tag reachable."""
    expected_source = Path("deploy/preview-supervisor.yaml").read_text().rstrip()
    deployed = json.loads(
        command(
            "gcloud",
            "workflows",
            "describe",
            SUPERVISOR,
            f"--project={PROJECT}",
            f"--location={REGION}",
            "--format=json",
        )
    )
    require(deployed["sourceContents"].rstrip() == expected_source, "Supervisor source drift")
    require(
        deployed["serviceAccount"].endswith(
            "/website-supervisor@chipironchess.iam.gserviceaccount.com"
        ),
        "Unexpected supervisor identity",
    )
    started = int(time.time())
    inputs = {
        "candidate_revision": data["candidate"]["revision"],
        "baseline_revision": data["baseline"]["revision"],
        "website_commit": data["website_commit"],
        "engine_version": data["identity"]["engine_version"],
        "engine_wheel_sha256": data["identity"]["engine_wheel_sha256"],
        "model_id": data["identity"]["model_id"],
        "started_at": started,
        "expires_at": started + 86400,
    }
    execution = json.loads(
        command(
            "gcloud",
            "workflows",
            "execute",
            SUPERVISOR,
            f"--project={PROJECT}",
            f"--location={REGION}",
            "--format=json",
            "--disable-concurrency-quota-overflow-buffering",
            "--call-log-level=log-errors-only",
            "--data=" + json.dumps(inputs),
        )
    )
    require(execution["state"] == "ACTIVE", "Supervisor failed to start; preview refused")
    require(
        execution["workflowRevisionId"] == deployed["revisionId"],
        "Supervisor revision changed while arming",
    )
    deadline = time.monotonic() + 60
    while True:
        execution = json.loads(
            command(
                "gcloud",
                "workflows",
                "executions",
                "describe",
                execution["name"],
                f"--project={PROJECT}",
                f"--location={REGION}",
                "--format=json",
            )
        )
        require(
            execution["state"] == "ACTIVE",
            f"Supervisor stopped before deployment: {execution['name']}",
        )
        steps = execution.get("status", {}).get("currentSteps", [])
        if any(s.get("routine") == "observe" and s.get("step") == "short_wait" for s in steps):
            break  # Input validation and a real service read/traffic check succeeded.
        require(time.monotonic() < deadline, "Supervisor did not acknowledge the baseline")
        time.sleep(3)
    return {
        "execution": execution["name"],
        "workflow_revision": execution["workflowRevisionId"],
        "source_sha256": hashlib.sha256(expected_source.encode()).hexdigest(),
        "expires_at": inputs["expires_at"],
        "initial_state": execution["state"],
        "stop_estimate_eur": 3,
        "allowance_eur": 5,
    }


def restore(data):
    old = data["baseline"]
    require_editorial_identity(old.get("identity", {}))
    revision(old["revision"], old["digest"])
    current = service()
    require(
        traffic(current) in (old["traffic"], {data["candidate"]["revision"]: 100}),
        "Production changed independently; refuse to overwrite it",
    )
    tag = tagged(current)
    require(
        tag is None or tag["revisionName"] == data["candidate"]["revision"], "Foreign preview tag"
    )
    switch_traffic(old["revision"], remove_tag=tag is not None)
    result = (
        probe(PUBLIC_URL, old["identity"], old["revision"]) if "identity" in old else legacy_probe()
    )
    return {"target": old, "probe": result}


def wait_settled(expected_revision=None):
    """A timed-out CLI does not cancel its Cloud Run operation."""
    deadline = time.monotonic() + 180
    while True:
        current = service()
        status = current["status"]
        ready = [
            condition for condition in status.get("conditions", []) if condition["type"] == "Ready"
        ]
        if (
            int(status.get("observedGeneration", -1)) >= int(current["metadata"]["generation"])
            and ready
            and ready[0].get("status") in ("True", "False")
            and (
                expected_revision is None
                or status.get("latestCreatedRevisionName") == expected_revision
            )
        ):
            return
        require(
            time.monotonic() < deadline,
            "Cloud operation unresolved; retain receipt and run Rollback after settlement",
        )
        time.sleep(5)


def execute(directory, runtime_account):
    github_guard()
    directory = Path(directory)
    data = json.loads((directory / "input.json").read_text())
    require(data["operation"] in ("preview", "promote", "rollback"), "Unknown operation")
    require(
        re.fullmatch(r"website-runtime@chipironchess\.iam\.gserviceaccount\.com", runtime_account),
        "Dedicated runtime identity required",
    )
    data.update(
        status="running",
        run_id=int(os.environ["GITHUB_RUN_ID"]),
        run_attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]),
        workflow_commit=os.environ["GITHUB_SHA"],
    )
    receipt = directory / "release.json"

    def save():
        receipt.write_text(json.dumps(data, indent=2) + "\n")

    save()
    changed = False
    try:
        if data["operation"] == "preview":
            film = os.environ.get("ENCORE_YOUTUBE_ID", "")
            require(
                not film or re.fullmatch(r"[a-zA-Z0-9_-]{11}", film),
                "ENCORE_YOUTUBE_ID must be empty or an eleven-character video ID",
            )
            data["encore_youtube_id"] = film
            data["baseline"] = snapshot()
            save()  # Preserve the rollback identity before the first publication/mutation.
            data["published_image"] = published_image(data, directory)
            suffix = f"w-{data['source_run']}-{data['run_id']}-{data['run_attempt']}"
            name = f"{SERVICE}-{suffix}"
            require(len(name) <= 63, "Revision name too long")
            data["candidate"] = {"revision": name, "digest": data["published_image"]}
            save()
            current = service()
            require(
                traffic(current) == data["baseline"]["traffic"],
                "Production changed during publication",
            )
            require(tagged(current) is None, "A different preview appeared during publication")
            data["supervisor"] = arm_supervisor(data)
            save()
            current = service()
            require(
                traffic(current) == data["baseline"]["traffic"] and tagged(current) is None,
                "Service changed while arming the supervisor",
            )
            changed = True
            data["mutation_uncertain"] = True
            save()
            with measure("revision_import"):
                editorial_bucket = os.environ.get("WEBSITE_EDITORIAL_BUCKET", "")
                require(
                    not editorial_bucket
                    or re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", editorial_bucket),
                    "Invalid editorial bucket",
                )
                content_environment = f"ENCORE_YOUTUBE_ID={film}"
                if editorial_bucket:
                    content_environment += f",CONTENT_GCS_BUCKET={editorial_bucket}"
                cloud(
                    "deploy",
                    SERVICE,
                    f"--image={data['published_image']}",
                    f"--revision-suffix={suffix}",
                    f"--service-account={runtime_account}",
                    "--cpu=1",
                    "--memory=768Mi",
                    "--concurrency=4",
                    "--timeout=30",
                    "--min-instances=0",
                    "--max-instances=2",
                    "--no-cpu-boost",
                    "--cpu-throttling",
                    "--no-traffic",
                    f"--update-env-vars={content_environment}",
                )
            # Activate routing only after checking the ready immutable revision
            # and the captured baseline again.
            revision(name, data["published_image"], encore_id=film)
            current = service()
            require(
                traffic(current) == data["baseline"]["traffic"] and tagged(current) is None,
                "Service changed before preview tag activation",
            )
            cloud("services", "update-traffic", SERVICE, f"--update-tags={TAG}={name}")
            data["mutation_uncertain"] = False
            current = wait_traffic(data["baseline"]["traffic"])
            tag = tagged(current)
            require(tag and tag["revisionName"] == name, "Preview revision missing")
            data["preview_url"] = tag["url"]
            verify_preview(data, current)
            data["route_readiness"] = wait_preview_route(
                data["preview_url"], data["identity"], name
            )
            data["probe"] = probe(data["preview_url"], data["identity"], name)
        elif data["operation"] == "promote":
            verify_preview(data, service())
            data["pre_promotion_probe"] = probe(
                data["preview_url"], data["identity"], data["candidate"]["revision"]
            )
            verify_preview(data, service())
            save()
            changed = True
            switch_traffic(data["candidate"]["revision"], remove_tag=True)
            data["probe"] = probe(PUBLIC_URL, data["identity"], data["candidate"]["revision"])
        else:
            changed = True
            wait_settled()
            data["recovery"] = restore(data)
        data["traffic_after"] = traffic(service())
        data["status"] = "passed"
        data["deployment_record"] = record_release(data)
    except BaseException as error:
        data["status"] = "failed"
        data["error"] = str(error)
        if changed and data["operation"] in ("preview", "promote"):
            # Only restore the captured baseline when no independent traffic/tag change occurred.
            try:
                wait_settled(
                    data["candidate"]["revision"] if data.get("mutation_uncertain") else None
                )
                data["recovery"] = restore(data)
            except BaseException as recovery_error:
                data["recovery_error"] = str(recovery_error)
        raise
    finally:
        save()
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as output:
            output.write(f"### {data['operation'].title()} passed\n\n")
            target = data["baseline"] if data["operation"] == "rollback" else data["candidate"]
            output.write(f"Revision `{target['revision']}`; image `{target['digest']}`.\n\n")
            if data["operation"] == "rollback" and "identity" not in target:
                output.write(
                    "Legacy rollback: page availability only; engine identity remains unqualified.\n\n"
                )
            if data["operation"] == "preview":
                output.write(
                    f"[Review the preview]({data['preview_url']}). Ordinary traffic is unchanged.\n\n"
                )
                output.write(f"For Promote or Rollback, use preview run **{data['run_id']}**.\n")
                output.write(
                    f"\nAutonomous observation/expiry: `{data['supervisor']['execution']}`. "
                    f"Expiry (Unix UTC): `{data['supervisor']['expires_at']}`.\n"
                )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    ready = sub.add_parser("prepare", help="Download/verify evidence; no cloud access")
    ready.add_argument("operation", choices=("preview", "promote", "rollback"))
    ready.add_argument("run_id")
    ready.add_argument("--directory", default="work/release")
    run = sub.add_parser("execute", help="Mutate only within the enabled main workflow")
    run.add_argument("--directory", default="work/release")
    run.add_argument("--runtime-account", required=True)
    run.add_argument("--apply", action="store_true", required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        github_guard()
        prepare(args.operation, args.run_id, args.directory)
    else:
        execute(args.directory, args.runtime_account)


if __name__ == "__main__":

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    main()
