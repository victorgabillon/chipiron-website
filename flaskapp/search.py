"""Bound the lifetime and concurrency of the website's engine work."""

import json
import logging
import os
import subprocess
import sys
import threading
import time

SEARCH_TIMEOUT_SECONDS = 20
_slot = threading.BoundedSemaphore(1)


class SearchBusy(RuntimeError):
    pass


class SearchFailed(RuntimeError):
    pass


def search(game: str, moves: list[str]) -> dict:
    if not _slot.acquire(blocking=False):
        raise SearchBusy("The engine is busy. Please retry shortly.")
    started = time.monotonic()
    try:
        environment = {
            key: value
            for key, value in os.environ.items()
            if key in {"PATH", "LANG", "LC_ALL", "SYSTEMROOT"}
        }
        environment.update(
            {
                "HF_HUB_OFFLINE": "1",
                "HF_HUB_DISABLE_TELEMETRY": "1",
                "OMP_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )
        completed = subprocess.run(
            [sys.executable, "-m", "flaskapp.search_worker"],
            input=json.dumps({"game": game, "moves": moves}),
            text=True,
            capture_output=True,
            timeout=SEARCH_TIMEOUT_SECONDS,
            env=environment,
            check=False,
        )
        if completed.returncode:
            logging.getLogger(__name__).error(
                "Engine process failed (%s): %s", completed.returncode, completed.stderr[-2000:]
            )
            raise SearchFailed("The engine could not finish this search. Please retry.")
        result = json.loads(completed.stdout)
        result["request_ms"] = round((time.monotonic() - started) * 1000, 2)
        return result
    except subprocess.TimeoutExpired as error:
        raise SearchFailed("The search reached its time limit. Please retry.") from error
    except (OSError, ValueError) as error:
        raise SearchFailed("The engine returned an unreadable response. Please retry.") from error
    finally:
        _slot.release()
