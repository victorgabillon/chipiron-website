"""Select trusted main-run evidence before any cloud authentication or mutation."""

import hashlib
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path

from scripts.check_image_archive import require, verify_archive
from scripts.phase_timings import measure

REPO = "victorgabillon/chipiron-website"
REPO_ID = 1012656153
OWNER_ID = 7643316
RELEASE_WORKFLOW = ".github/workflows/release.yml"
SHA = re.compile(r"[0-9a-f]{40}\Z")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")


def command(*args, timeout=120):
    return subprocess.check_output(args, text=True, timeout=timeout).strip()


def api(path):
    return json.loads(command("gh", "api", f"repos/{REPO}/{path}"))


def post(path, body):
    result = subprocess.run(
        ["gh", "api", "--method", "POST", f"repos/{REPO}/{path}", "--input", "-"],
        input=json.dumps(body),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


def record_release(data):
    """GitHub deployment metadata outlives the short-lived large Actions artifacts."""
    production = data["operation"] != "preview"
    target = data["baseline"] if data["operation"] == "rollback" else data["candidate"]
    identity = (
        data["baseline"].get("identity") if data["operation"] == "rollback" else data["identity"]
    )
    ref = identity["website_commit"] if identity else data["workflow_commit"]
    deployment = post(
        "deployments",
        {
            "ref": ref,
            "auto_merge": False,
            "required_contexts": [],
            "environment": "cloud-production" if production else "cloud-preview",
            "production_environment": production,
            "transient_environment": not production,
            "description": f"Website {data['operation']}: {target['revision']}",
            "payload": {"website_release": data},
        },
    )
    post(
        f"deployments/{deployment['id']}/statuses",
        {
            "state": "success",
            "auto_inactive": False,
            "environment_url": "https://chipiron-759534873716.europe-west1.run.app"
            if production
            else data["preview_url"],
            "log_url": f"https://github.com/{REPO}/actions/runs/{data['run_id']}",
        },
    )
    return deployment["id"]


def release_records(environment):
    for page in range(1, 11):
        entries = api(f"deployments?environment={environment}&per_page=100&page={page}")
        for entry in entries:
            data = entry.get("payload", {}).get("website_release")
            if entry.get("creator", {}).get("login") == "github-actions[bot]" and data:
                yield entry, data
        if len(entries) < 100:
            return
    raise ValueError("Release history exceeds the bounded lookup; use the retained receipt")


def recorded_preview(run):
    for entry, data in release_records("cloud-preview"):
        if data.get("run_id") == run["id"] and data.get("run_attempt") == run["run_attempt"]:
            require(
                data["workflow_commit"] == run["head_sha"], "Receipt workflow identity mismatch"
            )
            statuses = api(f"deployments/{entry['id']}/statuses")
            require(
                statuses and statuses[0]["state"] == "success", "Preview record is not successful"
            )
            return data
    raise ValueError("No durable preview receipt for this successful run")


def validate_run(run, workflow, event, *, recovery=False):
    require(run["repository"]["id"] == REPO_ID, "Wrong repository")
    require(run["repository"]["owner"]["id"] == OWNER_ID, "Wrong repository owner")
    require(run["head_repository"]["id"] == REPO_ID, "Foreign source repository")
    require(run["head_branch"] == "main", "Only main evidence is accepted")
    require(run["path"] == workflow and run["event"] == event, "Wrong workflow or event")
    conclusions = ("success", "failure", "cancelled", "timed_out") if recovery else ("success",)
    require(
        run["status"] == "completed" and run["conclusion"] in conclusions, "Run is not eligible"
    )
    require(SHA.fullmatch(run["head_sha"]), "Invalid source commit")


def trusted_run(run_id, workflow, event, *, recovery=False):
    require(str(run_id).isdigit() and int(run_id) > 0, "Use a numeric Actions run ID")
    run = api(f"actions/runs/{run_id}")
    validate_run(run, workflow, event, recovery=recovery)
    comparison = api(f"compare/{run['head_sha']}...main")
    require(comparison["status"] in ("ahead", "identical"), "Source is no longer on main")
    return run


def extract_artifact(archive, destination, allowed, required, max_bytes):
    """Only flat, regular, allowlisted files; no Zip Slip, links or zip bombs."""
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        names = [entry.filename for entry in entries]
        require(len(names) == len(set(names)), "Duplicate artifact entries")
        require(set(names) <= set(allowed) and set(required) <= set(names), "Artifact file set")
        require(sum(entry.file_size for entry in entries) <= max_bytes, "Oversized artifact")
        for entry in entries:
            mode = (entry.external_attr >> 16) & 0o170000
            require(mode in (0, 0o100000), "Artifact contains a non-file")
            require("/" not in entry.filename and "\\" not in entry.filename, "Artifact path")
        destination.mkdir(parents=True, exist_ok=True)
        for entry in entries:
            with source.open(entry) as incoming, (destination / entry.filename).open("xb") as out:
                while chunk := incoming.read(1024 * 1024):
                    out.write(chunk)


def artifact(run, name, destination, allowed, required, max_bytes):
    items = api(f"actions/runs/{run['id']}/artifacts?per_page=100")
    require(items["total_count"] <= 100, "Unexpected artifact count")
    matches = [item for item in items["artifacts"] if item["name"] == name]
    require(len(matches) == 1, "Missing or ambiguous artifact; never rebuild during release")
    item = matches[0]
    require(
        not item["expired"] and item["size_in_bytes"] <= max_bytes, "Expired/oversized artifact"
    )
    require(DIGEST.fullmatch(item.get("digest", "")), "Missing GitHub artifact digest")
    require(item["workflow_run"]["head_sha"] == run["head_sha"], "Artifact source mismatch")
    archive = destination.with_suffix(".zip")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with measure("artifact_download", bytes=item["size_in_bytes"]), archive.open("xb") as out:
        subprocess.run(
            ["gh", "api", f"repos/{REPO}/actions/artifacts/{item['id']}/zip"],
            stdout=out,
            check=True,
            timeout=240,
        )
    with measure("artifact_checksum"), archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        require("sha256:" + digest == item["digest"], "GitHub artifact checksum mismatch")
    with measure("artifact_extract"):
        extract_artifact(archive, destination, allowed, required, max_bytes)
    return {"id": item["id"], "name": name, "digest": item["digest"]}


def verify_search_budgets(path, container, commit, image_id):
    """Bind the optional new receipt; retain older, already-qualified images."""
    if "search_budget_qualification" not in container:
        require(not path.exists(), "Budget receipt without container qualification")
        return
    require(path.is_file(), "Missing search-budget receipt")
    receipt = json.loads(path.read_text())
    require(receipt.get("status") == "passed", "Search-budget qualification failed")
    require(receipt.get("website_commit") == commit, "Search-budget source mismatch")
    require(
        receipt.get("image_id") == container.get("image_id") == image_id,
        "Search-budget image mismatch",
    )
    pairs = receipt.get("results")
    require(
        isinstance(pairs, list) and pairs == container["search_budget_qualification"],
        "Search-budget/container evidence mismatch",
    )
    expected = {
        (history, budget)
        for history in ("opening", "developed", "reduced_material")
        for budget in (500, 1000)
    }
    require(
        len(pairs) == 6 and {(p.get("history"), p.get("budget")) for p in pairs} == expected,
        "Incomplete search-budget matrix",
    )
    for pair in pairs:
        require(
            pair.get("identity", {}).get("website_commit") == commit,
            "Search-budget pair source mismatch",
        )
        require(
            pair.get("refusal_and_session_checks") == "passed",
            "Search-budget refusal/session checks failed",
        )
        samples = pair.get("samples", [])
        require(
            [s.get("phase") for s in samples] == ["fresh", "warm"], "Incomplete fresh/warm pair"
        )
        require(
            all(
                s.get("status") == 200
                and s.get("response", {}).get("search", {}).get("tree_branch_limit")
                == pair["budget"]
                for s in samples
            ),
            "Invalid search-budget response",
        )


def prepare(operation, run_id, directory):
    directory = Path(directory)
    require(not (directory / "input.json").exists(), "Use a fresh release directory")
    if operation == "preview":
        run = trusted_run(run_id, ".github/workflows/ci.yaml", "push")
        commit = run["head_sha"]
        small = directory / "evidence"
        evidence = artifact(
            run,
            f"website-evidence-{commit}",
            small,
            [
                "browser-receipt.json",
                "website-desktop.png",
                "website-mobile.png",
                "container-receipt.json",
                "package-receipt.json",
                "package-wheel.sha256",
                "image-archive-receipt.json",
                "phase-timings.jsonl",
                "cache-receipt.json",
                "build-progress.jsonl",
                "search-budget-receipt.json",
                *[
                    f"encore-{view}-{width}.png"
                    for view in ("ecosystem", "cinema")
                    for width in (320, 390, 768, 1440)
                ],
            ],
            [
                "container-receipt.json",
                "package-receipt.json",
                "package-wheel.sha256",
                "image-archive-receipt.json",
            ],
            10 * 1024 * 1024,
        )
        large = directory / "image"
        image = artifact(
            run,
            f"website-image-{commit}",
            large,
            ["image.tar.gz", "image.tar.gz.sha256"],
            ["image.tar.gz", "image.tar.gz.sha256"],
            2 * 1024**3,
        )
        with measure("release_archive_verify"):
            verification = verify_archive(
                large / "image.tar.gz",
                large / "image.tar.gz.sha256",
                small / "container-receipt.json",
            )
        recorded = json.loads((small / "image-archive-receipt.json").read_text())
        require(
            verification == recorded and recorded["website_commit"] == commit,
            "Archive differs from main's verified image",
        )
        container = json.loads((small / "container-receipt.json").read_text())
        verify_search_budgets(
            small / "search-budget-receipt.json", container, commit, recorded["image_id"]
        )
        identity = container["results"][0]["identity"]
        require(identity["website_commit"] == commit, "Container identity mismatch")
        # Source identities come from this exact successful main commit, not the current checkout.
        lock = subprocess.check_output(["git", "show", f"{commit}:requirements.lock"], timeout=30)
        wheel_hash = (small / "package-wheel.sha256").read_text().split()[0]
        require(re.fullmatch(r"[a-f0-9]{64}", wheel_hash), "Invalid website wheel hash")
        model = json.loads(
            command("git", "show", f"{commit}:flaskapp/models/prelu_no_bug/manifest.json")
        )
        data = {
            "schema": 1,
            "operation": operation,
            "source_run": int(run_id),
            "website_commit": commit,
            "image_id": recorded["image_id"],
            "archive": recorded,
            "artifacts": [evidence, image],
            "identity": identity,
            "lock_sha256": hashlib.sha256(lock).hexdigest(),
            "website_wheel_sha256": wheel_hash,
            "model": model,
        }
    else:
        run = trusted_run(
            run_id, RELEASE_WORKFLOW, "workflow_dispatch", recovery=operation == "rollback"
        )
        if run["conclusion"] == "success":
            data = recorded_preview(run)
            require(data.get("status") == "passed", "Invalid successful preview receipt")
        else:
            location = directory / "recovery"
            artifact(
                run,
                f"release-{run_id}-{run['run_attempt']}",
                location,
                ["release.json", "phase-timings.jsonl"],
                ["release.json"],
                1024 * 1024,
            )
            data = json.loads((location / "release.json").read_text())
            require(
                data["workflow_commit"] == run["head_sha"]
                and data["run_attempt"] == run["run_attempt"],
                "Recovery receipt source mismatch",
            )
            require("baseline" in data and "candidate" in data, "No captured recovery targets")
        require(data.get("schema") == 1, "Invalid release receipt schema")
        require(
            data["operation"] == "preview", "Promote/rollback takes the successful PREVIEW run ID"
        )
        require(data["run_id"] == int(run_id), "Preview run mismatch")
        data["preview_run"] = int(run_id)
        data["operation"] = operation
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "input.json").write_text(json.dumps(data, indent=2) + "\n")
    return data


def github_guard():
    require(
        os.environ.get("GITHUB_REPOSITORY") == REPO, "Release only runs in the approved repository"
    )
    require(os.environ.get("GITHUB_REF") == "refs/heads/main", "Release only runs on main")
    require(os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch", "Manual dispatch required")
    require(os.environ.get("WEBSITE_DEPLOYMENT_ENABLED") == "true", "Deployment is disabled")
