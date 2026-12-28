"""Exercise supervisor interruption without an image, daemon call or download."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("interrupt_at", ["run", "exec"])
def test_sigterm_and_failed_log_read_still_remove_owned_container(tmp_path, interrupt_at):
    docker = tmp_path / "docker"
    docker.write_text(
        f"#!{sys.executable}\n"
        "import json, os, signal, sys\n"
        "from pathlib import Path\n"
        "args=sys.argv[1:]\n"
        "record=Path(os.environ['FAKE_DOCKER_RECORD'])\n"
        "if args[:2]==['image','inspect']:\n"
        " print(json.dumps([{'Config':{'User':'10001:10001',"
        "'Cmd':['gunicorn','--config','gunicorn.conf.py','flaskapp.flask_app:app'],"
        "'Labels':{'org.opencontainers.image.revision':'a'*40}}}]))\n"
        "elif args[0]=='run':\n"
        " record.write_text(json.dumps({'created':args[args.index('--name')+1]}))\n"
        "elif args[0]=='logs':\n"
        " sys.exit(2)\n"
        "elif args[0]=='rm':\n"
        " data=json.loads(record.read_text());data['removed']=args[-1]\n"
        " record.write_text(json.dumps(data))\n"
        "if args[0]==os.environ['FAKE_DOCKER_INTERRUPT_AT']:\n"
        " os.kill(os.getppid(),signal.SIGTERM)\n"
    )
    docker.chmod(0o755)
    record = tmp_path / "lifecycle.json"
    environment = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "FAKE_DOCKER_RECORD": str(record),
        "FAKE_DOCKER_INTERRUPT_AT": interrupt_at,
    }
    output = tmp_path / "receipt.json"
    script = Path(__file__).resolve().parents[1] / "scripts" / "check_container.py"
    result = subprocess.run(
        [sys.executable, str(script), "fixture-image", "--output", str(output)],
        env=environment,
        capture_output=True,
        timeout=5,
        check=False,
    )
    assert result.returncode != 0
    lifecycle = json.loads(record.read_text())
    assert lifecycle["removed"] == lifecycle["created"]
    assert not output.exists(), "An interrupted check must not write a success receipt."
