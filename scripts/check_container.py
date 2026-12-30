"""Test the actual default command, non-root user and two ports without networking."""

import argparse
import hashlib
import json
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path


def docker(*args, **kwargs):
    return subprocess.check_output(["docker", *args], text=True, timeout=100, **kwargs).strip()


def check_image(image):
    description = json.loads(docker("image", "inspect", image))[0]
    commit = description["Config"]["Labels"]["org.opencontainers.image.revision"]
    assert description["Config"]["User"] == "10001:10001"
    assert description["Config"]["Cmd"] == [
        "gunicorn",
        "--config",
        "gunicorn.conf.py",
        "flaskapp.flask_app:app",
    ]
    results = []
    bytecode = None
    histories_path = (
        Path(__file__).resolve().parents[1] / "docs/review/search-budget-histories.json"
    )
    histories = json.loads(histories_path.read_text())["histories"]
    assert [(h["name"], len(h["moves"])) for h in histories] == [
        ("opening", 1),
        ("developed", 15),
        ("reduced_material", 57),
    ]
    budget_results = []
    cases = [(8080, None), (8091, None)] + [
        (8080, (history, budget)) for history in histories for budget in (500, 1000)
    ]
    for port, budget_case in cases:
        start = time.monotonic()
        container = f"chipiron-website-check-{uuid.uuid4().hex}"
        try:
            docker(
                "run",
                "--pull=never",
                "--name",
                container,
                "--detach",
                "--network=none",
                "--memory=768m",
                "--cpus=1",
                "--pids-limit=64",
                "--read-only",
                "--tmpfs=/tmp:rw,noexec,nosuid,size=32m",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--env",
                f"PORT={port}",
                image,
            )
            ready = """
import time, urllib.request
deadline = time.monotonic() + 15
while True:
    try:
        assert urllib.request.urlopen('http://127.0.0.1:PORT/readyz', timeout=1).status == 200
        break
    except Exception:
        if time.monotonic() > deadline:
            raise
        time.sleep(0.05)
""".replace("PORT", str(port))
            docker("exec", container, "python", "-c", ready)
            ready_ms = round((time.monotonic() - start) * 1000, 2)
            assert docker("exec", container, "id", "-u") == "10001"
            if bytecode is None:
                bytecode = json.loads(
                    docker(
                        "exec",
                        container,
                        "python",
                        "-c",
                        "import json,sysconfig;from pathlib import Path;"
                        "p=Path(sysconfig.get_path('purelib'))/'torch';"
                        "print(json.dumps({'torch_source_files':len(list(p.rglob('*.py'))),"
                        "'torch_bytecode_files':len(list(p.rglob('*.pyc')))}))",
                    )
                )
            if budget_case is not None:
                history, budget = budget_case
                script = Path(__file__).with_name("check_search_budgets.py").read_text()
                result = json.loads(
                    docker(
                        "exec",
                        "-i",
                        container,
                        "python",
                        "-",
                        f"http://127.0.0.1:{port}",
                        commit,
                        json.dumps(history),
                        str(budget),
                        hashlib.sha256(
                            histories_path.parents[2].joinpath("requirements.lock").read_bytes()
                        ).hexdigest(),
                        input=script,
                    )
                )
                peak = int(docker("exec", container, "cat", "/sys/fs/cgroup/memory.peak"))
                assert peak < 768 * 1024**2
                budget_results.append({"cgroup_peak_bytes": peak, **result})
                Path("work/search-budget-receipt.json").write_text(
                    json.dumps(
                        {
                            "status": "partial" if len(budget_results) < 6 else "passed",
                            "image_id": description["Id"],
                            "website_commit": commit,
                            "results": budget_results,
                        },
                        indent=2,
                    )
                    + "\n"
                )
                continue
            script = Path(__file__).with_name("check_service.py").read_text()
            result = json.loads(
                docker(
                    "exec",
                    "-i",
                    container,
                    "python",
                    "-",
                    f"http://127.0.0.1:{port}",
                    commit,
                    "--concurrent",
                    "--both-sides",
                    "--evidence",
                    "--family-assets",
                    "--morpion",
                    "--morpion-5d",
                    input=script,
                )
            )
            peak = int(docker("exec", container, "cat", "/sys/fs/cgroup/memory.peak"))
            results.append(
                {"port": port, "ready_ms": ready_ms, "cgroup_peak_bytes": peak, **result}
            )
        except BaseException as error:
            if budget_case is not None:
                Path("work/search-budget-receipt.json").write_text(
                    json.dumps(
                        {
                            "status": "failed",
                            "image_id": description["Id"],
                            "website_commit": commit,
                            "failed_history": budget_case[0]["name"],
                            "failed_budget": budget_case[1],
                            "error_type": type(error).__name__,
                            "results": budget_results,
                            "failure_detail": "Retained in the hosted operation log",
                        },
                        indent=2,
                    )
                    + "\n"
                )
            raise
        finally:
            # Only the disposable container created by this invocation is retired.
            try:
                print(docker("logs", container), file=sys.stderr)
            finally:
                docker("rm", "--force", container)
    assert len(budget_results) == 6
    return {
        "image_id": description["Id"],
        "image_size_bytes": description["Size"],
        "website_commit": commit,
        "network": "none",
        "cpu_limit": 1,
        "memory_limit_mib": 768,
        "bytecode": bytecode,
        "results": results,
        "search_budget_qualification": budget_results,
    }


if __name__ == "__main__":

    def terminate(signum, _frame):
        # GNU timeout sends SIGTERM: unwind the container's cleanup block.
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--output", type=Path, default=Path("work/container-receipt.json"))
    args = parser.parse_args()
    receipt = check_image(args.image)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))
