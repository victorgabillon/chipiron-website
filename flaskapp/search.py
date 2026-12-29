"""One owned, reusable import process; fresh players and bounded searches."""

import atexit
import json
import os
import selectors
import signal
import subprocess
import sys
import threading
import time

from flaskapp.games import DEFAULT_SEARCH_BUDGET, validate_search_budget

SEARCH_TIMEOUT_SECONDS = 20
MAX_FRAME_BYTES = 32768
MAX_WORKER_REQUESTS = 100


class SearchBusy(RuntimeError):
    pass


class SearchFailed(RuntimeError):
    pass


class EngineWorker:
    """Own admission, IPC, cancellation and reaping for one web worker process."""

    def __init__(self):
        self._slot = threading.BoundedSemaphore(1)
        self._lifecycle = threading.Lock()
        self._process = None
        self._requests = 0
        self._imports_ms = 0
        self._closed = False
        self._generation = 0
        self._job_generation = 0

    def _stop(self, *, cancel=False):
        with self._lifecycle:
            if cancel:
                self._generation += 1
            child, self._process = self._process, None
            self._requests = 0
            if child is None:
                return
            if child.poll() is None:
                # No cooperative engine handler can postpone a cancellation/deadline.
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            child.wait(timeout=2)
            child.stdin.close()
            child.stdout.close()

    def cancel(self):
        """Cancel the current job/process; a later request starts a clean process."""
        self._stop(cancel=True)

    def close(self):
        """Web-worker shutdown: refuse new jobs and reap even an active child."""
        with self._lifecycle:
            self._closed = True
        self._stop()

    @staticmethod
    def _wait(stream, event, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        with selectors.DefaultSelector() as selector:
            selector.register(stream, event)
            if not selector.select(remaining):
                raise TimeoutError

    def _read(self, child, deadline):
        frame = bytearray()
        while True:
            self._wait(child.stdout, selectors.EVENT_READ, deadline)
            chunk = os.read(child.stdout.fileno(), min(4096, MAX_FRAME_BYTES + 1 - len(frame)))
            if not chunk:
                raise ValueError("Engine process exited")
            frame.extend(chunk)
            if len(frame) > MAX_FRAME_BYTES:
                raise ValueError("Oversized engine response")
            if b"\n" in frame:
                if not frame.endswith(b"\n") or frame.count(b"\n") != 1:
                    raise ValueError("Unexpected engine frames")
                return json.loads(frame)

    def _start(self, deadline):
        with self._lifecycle:
            if self._closed:
                raise SearchFailed("The engine is shutting down.")
            if self._job_generation != self._generation:
                raise SearchFailed("The search was cancelled. Please retry.")
            child = self._process
            if child is None:
                environment = {
                    k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "LC_ALL"}
                }
                environment.update(
                    HF_HUB_OFFLINE="1",
                    HF_HUB_DISABLE_TELEMETRY="1",
                    OMP_NUM_THREADS="1",
                    MKL_NUM_THREADS="1",
                    OPENBLAS_NUM_THREADS="1",
                    PYTHONDONTWRITEBYTECODE="1",
                    WEBSITE_WORKER_PARENT=str(os.getpid()),
                )
                child = subprocess.Popen(
                    [sys.executable, "-m", "flaskapp.search_worker"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    # No unbounded stderr pipe or retained engine log buffer.
                    stderr=subprocess.DEVNULL,
                    bufsize=0,
                    env=environment,
                    start_new_session=True,
                )
                self._process = child
                os.set_blocking(child.stdin.fileno(), False)
                os.set_blocking(child.stdout.fileno(), False)
        if self._requests == 0:
            ready = self._read(child, deadline)
            if not isinstance(ready, dict) or ready.get("status") != "ready":
                raise ValueError("Engine startup failed")
            self._imports_ms = ready.get("imports_ms", 0)
        return child

    def search(self, game, moves, *, include_evidence=False, search_budget=DEFAULT_SEARCH_BUDGET):
        if not isinstance(include_evidence, bool):
            raise ValueError("include_evidence must be a boolean")
        validate_search_budget(game, search_budget)
        with self._lifecycle:
            if not self._slot.acquire(blocking=False):
                raise SearchBusy("The engine is busy. Please retry shortly.")
            self._job_generation = self._generation
        started = time.monotonic()
        try:
            if self._process is not None and (
                self._process.poll() is not None or self._requests >= MAX_WORKER_REQUESTS
            ):
                self._stop()
            deadline = started + SEARCH_TIMEOUT_SECONDS
            child = self._start(deadline)
            request = {"game": game, "moves": moves, "search_budget": search_budget}
            if include_evidence:
                request["include_evidence"] = True
            payload = (json.dumps(request) + "\n").encode()
            if len(payload) > MAX_FRAME_BYTES:
                raise ValueError("Oversized engine request")
            view = memoryview(payload)
            while view:
                self._wait(child.stdin, selectors.EVENT_WRITE, deadline)
                try:
                    view = view[os.write(child.stdin.fileno(), view) :]
                except BlockingIOError:
                    continue
            result = self._read(child, deadline)
            if not isinstance(result, dict) or not isinstance(result.get("move"), str):
                raise ValueError("Malformed engine result")
            if (
                type(result.get("tree_branch_limit")) is not int
                or result["tree_branch_limit"] != search_budget
            ):
                raise ValueError("Engine result does not match the requested search budget")
            self._requests += 1
            result["imports_ms"] = self._imports_ms if self._requests == 1 else 0
            result["request_ms"] = round((time.monotonic() - started) * 1000, 2)
            return result
        except TimeoutError as error:
            self._stop()
            raise SearchFailed("The search reached its time limit. Please retry.") from error
        except (OSError, ValueError, TypeError) as error:
            self._stop()
            raise SearchFailed("The engine could not finish this search. Please retry.") from error
        except BaseException:
            self._stop()
            raise
        finally:
            self._slot.release()


_worker = EngineWorker()


def search(
    game: str,
    moves: list[str],
    *,
    include_evidence: bool = False,
    search_budget: int = DEFAULT_SEARCH_BUDGET,
) -> dict:
    return _worker.search(
        game, moves, include_evidence=include_evidence, search_budget=search_budget
    )


def shutdown():
    _worker.close()


atexit.register(shutdown)
