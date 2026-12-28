"""Persistent process ownership, deadlines, cancellation and CPU accounting."""

import importlib
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from flaskapp.identity import MODEL_DIR, verify_model
from flaskapp.search import EngineWorker, SearchBusy, SearchFailed

module = importlib.import_module("flaskapp.search")
WORKER = """
import json,sys,time
print('{"status":"ready"}',flush=True)
for line in sys.stdin:
    request=json.loads(line)
    if request['moves']==['sleep']:
        time.sleep(10)
    elif request['moves']==['crash']:
        sys.exit(7)
    elif request['moves']==['oversized']:
        print('x'*40000,flush=True)
        continue
    elif request['moves']==['malformed']:
        print('[]',flush=True)
        continue
    print(json.dumps({'move':'e7e5','evidence_requested':request.get('include_evidence',False)}),flush=True)
"""


@pytest.fixture
def owner(monkeypatch):
    original = subprocess.Popen
    children = []
    entered = threading.Event()

    def child(command, **kwargs):
        process = original([command[0], "-u", "-c", WORKER], **kwargs)
        children.append(process)
        entered.set()
        return process

    monkeypatch.setattr(subprocess, "Popen", child)
    instance = EngineWorker()
    yield instance, children, entered
    instance.close()
    assert all(process.poll() is not None for process in children)


def test_missing_or_changed_model(tmp_path):
    with pytest.raises(RuntimeError, match="missing"):
        verify_model(tmp_path)
    bundle = tmp_path / "model"
    shutil.copytree(MODEL_DIR, bundle)
    (bundle / "architecture.yaml").write_text("changed")
    with pytest.raises(RuntimeError, match="verification"):
        verify_model(bundle)


def test_import_process_is_reused_and_recycled(owner, monkeypatch):
    worker, children, _ = owner
    monkeypatch.setattr(module, "MAX_WORKER_REQUESTS", 2)
    for _ in range(3):
        assert worker.search("chess", ["e2e4"])["move"] == "e7e5"
    assert len(children) == 2 and children[0].poll() is not None


def test_optional_evidence_uses_same_owned_worker_without_changing_default_frame(owner):
    worker, children, _ = owner
    assert worker.search("chess", ["e2e4"])["evidence_requested"] is False
    assert worker.search("chess", ["e2e4"], include_evidence=True)["evidence_requested"] is True
    assert worker.search("chess", ["e2e4"])["evidence_requested"] is False
    assert len(children) == 1
    with pytest.raises(ValueError, match="boolean"):
        worker.search("chess", ["e2e4"], include_evidence="true")
    assert len(children) == 1


def test_concurrent_refusal_and_expired_child_is_killed_and_reaped(owner, monkeypatch):
    worker, children, entered = owner
    monkeypatch.setattr(module, "SEARCH_TIMEOUT_SECONDS", 0.3)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(worker.search, "chess", ["sleep"])
        assert entered.wait(2)
        with pytest.raises(SearchBusy):
            worker.search("checkers", [])
        with pytest.raises(SearchFailed, match="time limit"):
            future.result(timeout=3)
    assert len(children) == 1 and children[0].poll() is not None
    assert worker.search("chess", ["e2e4"])["move"] == "e7e5"
    assert len(children) == 2


@pytest.mark.parametrize("moves", [["crash"], ["malformed"], ["oversized"]])
def test_broken_process_is_discarded_before_next_job(owner, moves):
    worker, children, _ = owner
    with pytest.raises(SearchFailed):
        worker.search("chess", moves)
    assert children[0].poll() is not None
    assert worker.search("chess", ["e2e4"])["move"] == "e7e5"
    assert len(children) == 2


@pytest.mark.parametrize("closing", [False, True])
def test_cancel_or_shutdown_reaps_an_active_process(owner, closing):
    worker, children, entered = owner
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(worker.search, "chess", ["sleep"])
        assert entered.wait(2)
        worker.close() if closing else worker.cancel()
        with pytest.raises(SearchFailed):
            future.result(timeout=3)
    assert children[0].poll() is not None
    if closing:
        with pytest.raises(SearchFailed, match="shutting down"):
            worker.search("chess", ["e2e4"])
    else:
        assert worker.search("chess", ["e2e4"])["move"] == "e7e5"


def test_cpu_limit_advances_from_consumed_cpu_without_raising_hard_limit(monkeypatch):
    from types import SimpleNamespace

    from flaskapp import search_worker

    limits = []
    monkeypatch.setattr(search_worker.resource, "getrlimit", lambda _: (12, 50))
    monkeypatch.setattr(
        search_worker.resource,
        "getrusage",
        lambda _: SimpleNamespace(ru_utime=20.1, ru_stime=2.2),
    )
    monkeypatch.setattr(search_worker.resource, "setrlimit", lambda *args: limits.append(args))
    search_worker.arm_cpu_budget()
    assert limits == [(search_worker.resource.RLIMIT_CPU, (35, 50))]
    monkeypatch.setattr(search_worker.resource, "getrlimit", lambda _: (12, 30))
    with pytest.raises(RuntimeError, match="ceiling"):
        search_worker.arm_cpu_budget()


def test_cancel_after_admission_before_start_does_not_launch_a_process(owner, monkeypatch):
    worker, children, _ = owner
    admitted = threading.Event()
    proceed = threading.Event()
    original = worker._start

    def paused(deadline):
        admitted.set()
        assert proceed.wait(2)
        return original(deadline)

    monkeypatch.setattr(worker, "_start", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(worker.search, "chess", ["e2e4"])
        try:
            assert admitted.wait(2)
            worker.cancel()
        finally:
            proceed.set()
        with pytest.raises(SearchFailed, match="cancelled"):
            future.result(timeout=3)
    assert children == []
    assert worker.search("chess", ["e2e4"])["move"] == "e7e5"


def test_oversized_input_cannot_block_pipe_and_releases_admission(owner):
    worker, children, _ = owner
    with pytest.raises(SearchFailed):
        worker.search("chess", ["x" * 40000])
    assert children[0].poll() is not None
    assert worker.search("chess", ["e2e4"])["move"] == "e7e5"


def test_cpu_allowance_survives_multiple_cumulative_budgets():
    # Real unprivileged rlimit witness in a disposable process: total CPU exceeds
    # the 1s per-job allowance without raising the inherited hard ceiling.
    import sys

    script = """
import resource,time
from flaskapp import search_worker
search_worker.CPU_SECONDS=1
resource.setrlimit(resource.RLIMIT_CPU,(1,resource.RLIM_INFINITY))
for _ in range(5):
    search_worker.arm_cpu_budget()
    started=time.process_time()
    while time.process_time()-started<0.25:
        pass
assert time.process_time()>1
assert resource.getrlimit(resource.RLIMIT_CPU)[1]==resource.RLIM_INFINITY
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=5)


def test_owner_death_kills_persistent_engine_without_cooperative_shutdown():
    import sys

    # This subprocess becomes a subreaper solely to reap its orphaned grandchild.
    # The fake engine exits at EOF; the actual worker's prctl setup is exercised
    # without expensive engine imports by replacing only preload/recommend.
    script = """
import ctypes,json,os,signal,subprocess,sys
ctypes.CDLL(None).prctl(36,1,0,0,0)
parent_code='''
import json,os,subprocess,sys
code="from flaskapp import search_worker as w;w.preload=lambda:None;w.recommend=lambda *a:{};w.main()"
env=os.environ.copy();env['WEBSITE_WORKER_PARENT']=str(os.getpid())
child=subprocess.Popen([sys.executable,'-u','-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env)
assert json.loads(child.stdout.readline())['status']=='ready'
print(child.pid,flush=True)
os._exit(0)
'''
parent=subprocess.Popen([sys.executable,'-u','-c',parent_code],stdout=subprocess.PIPE,text=True)
pid=int(parent.stdout.readline());parent.wait(timeout=3)
_,status=os.waitpid(pid,0)
assert os.WIFSIGNALED(status) and os.WTERMSIG(status)==signal.SIGKILL,status
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=5)
