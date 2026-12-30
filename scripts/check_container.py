"""Test the actual default command, non-root user and two ports without networking."""

import argparse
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
    for port in (8080, 8091):
        start = time.monotonic()
        container = f"chipiron-website-check-{uuid.uuid4().hex}"
        try:
            docker(
                "run",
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
        finally:
            # Only the disposable container created by this invocation is retired.
            try:
                print(docker("logs", container), file=sys.stderr)
            finally:
                docker("rm", "--force", container)
    return {
        "image_id": description["Id"],
        "image_size_bytes": description["Size"],
        "website_commit": commit,
        "network": "none",
        "cpu_limit": 1,
        "memory_limit_mib": 768,
        "bytecode": bytecode,
        "results": results,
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
