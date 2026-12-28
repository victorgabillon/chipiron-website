"""Bounded public probe of the last recorded production promotion or rollback."""

import argparse
import json
from pathlib import Path

from scripts.check_image_archive import require
from scripts.release import PUBLIC_URL, probe
from scripts.release_evidence import RELEASE_WORKFLOW, api, release_records, trusted_run


def monitor(directory):
    for entry, receipt in release_records("cloud-production"):
        statuses = api(f"deployments/{entry['id']}/statuses")
        if not statuses or statuses[0]["state"] != "success":
            continue
        run = trusted_run(receipt["run_id"], RELEASE_WORKFLOW, "workflow_dispatch")
        require(receipt["workflow_commit"] == run["head_sha"], "Release workflow identity mismatch")
        require(receipt["status"] == "passed", "Invalid release")
        if receipt["operation"] == "promote":
            identity, revision = receipt["identity"], receipt["candidate"]["revision"]
        else:
            require(receipt["operation"] == "rollback", "Unexpected operation")
            require(
                "identity" in receipt["baseline"],
                "Legacy rollback has no qualified engine contract",
            )
            identity, revision = receipt["baseline"]["identity"], receipt["baseline"]["revision"]
        result = {"release_run": run["id"], **probe(PUBLIC_URL, identity, revision)}
        Path(directory).mkdir(parents=True, exist_ok=True)
        Path(directory, "monitor.json").write_text(json.dumps(result, indent=2) + "\n")
        print(f"Production {revision}: identity, chess, checkers and readiness passed")
        return result
    raise ValueError("No successful production release receipt; monitoring cannot infer identity")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default="work/monitor")
    monitor(parser.parse_args().directory)
