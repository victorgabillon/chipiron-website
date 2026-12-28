"""Bounded process lifetime, concurrent refusal, and required model verification."""

import importlib
import json
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from flaskapp.identity import MODEL_DIR, verify_model
from flaskapp.search import SearchBusy, SearchFailed, search


def test_missing_or_changed_model(tmp_path):
    with pytest.raises(RuntimeError, match="missing"):
        verify_model(tmp_path)
    bundle = tmp_path / "model"
    shutil.copytree(MODEL_DIR, bundle)
    (bundle / "architecture.yaml").write_text("changed")
    with pytest.raises(RuntimeError, match="verification"):
        verify_model(bundle)


def test_search_concurrency_and_timeout_recovery(monkeypatch):
    entered = threading.Event()
    release = threading.Event()

    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return subprocess.CompletedProcess(args, 0, json.dumps({"move": "e7e5"}), "")

    monkeypatch.setattr(subprocess, "run", slow)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(search, "chess", ["e2e4"])
        try:
            assert entered.wait(5)
            with pytest.raises(SearchBusy):
                search("checkers", [])
        finally:
            release.set()
        assert future.result()["move"] == "e7e5"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(SearchFailed, match="time limit"):
        search("chess", ["e2e4"])
    monkeypatch.setattr(subprocess, "run", slow)
    assert search("chess", ["e2e4"])["move"] == "e7e5"


def test_expired_child_is_killed_and_reaped(monkeypatch):
    module = importlib.import_module("flaskapp.search")
    original = subprocess.Popen
    children = []

    def sleeping_child(command, **kwargs):
        child = original([command[0], "-c", "import time; time.sleep(10)"], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", sleeping_child)
    monkeypatch.setattr(module, "SEARCH_TIMEOUT_SECONDS", 0.2)
    with pytest.raises(SearchFailed, match="time limit"):
        search("chess", ["e2e4"])
    assert len(children) == 1 and children[0].poll() is not None
