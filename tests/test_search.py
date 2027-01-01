"""Persistent process ownership, deadlines, cancellation and CPU accounting."""

import importlib
import json
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from flaskapp.games import QUALIFIED_SEARCH_BUDGETS, InvalidGame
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
    limit = request['search_budget']
    if request['moves']==['wrong-budget']:
        limit += 500
    print(json.dumps({'move':'e7e5','tree_branch_limit':limit,
        'evidence_requested':request.get('include_evidence',False)}),flush=True)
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


def test_budget_round_trip_and_per_request_reset_use_one_process(owner, monkeypatch):
    worker, children, _ = owner
    # Fake process only: this change never qualifies a real engine tier.
    monkeypatch.setitem(QUALIFIED_SEARCH_BUDGETS, "chess", (500, 1000))
    assert worker.search("chess", ["e2e4"], search_budget=1000)["tree_branch_limit"] == 1000
    assert worker.search("chess", ["e2e4"])["tree_branch_limit"] == 500
    assert len(children) == 1
    with pytest.raises(InvalidGame, match="search_budget"):
        worker.search("checkers", [], search_budget=1000)
    assert len(children) == 1


def test_unqualified_budget_refused_before_process_admission(owner):
    worker, children, _ = owner
    for budget in (None, True, 500.0, "500", 2000):
        with pytest.raises(InvalidGame, match="search_budget"):
            worker.search("chess", [], search_budget=budget)
    assert children == []


def test_mismatched_budget_reply_is_reaped_then_recovers(owner):
    worker, children, _ = owner
    with pytest.raises(SearchFailed):
        worker.search("chess", ["wrong-budget"])
    assert children[0].poll() is not None
    assert worker.search("chess", ["e2e4"])["tree_branch_limit"] == 500
    assert len(children) == 2


def test_http_budget_and_evidence_reach_the_owned_process(owner, monkeypatch):
    from flaskapp.flask_app import create_app

    worker, children, _ = owner
    monkeypatch.setitem(QUALIFIED_SEARCH_BUDGETS, "chess", (500, 1000))
    client = create_app({"TESTING": True, "SEARCH": worker.search}).test_client()
    response = client.post(
        "/api/move",
        json={"moves": ["e2e4"], "search_budget": 1000, "include_evidence": True},
    )
    assert response.status_code == 200
    assert response.json["search"]["tree_branch_limit"] == 1000
    assert response.json["search"]["evidence_requested"] is True
    assert len(children) == 1


def default_http_reply(client):
    response = client.post("/api/move", json={"moves": ["e2e4"]})
    assert response.status_code == 200
    payload = response.json
    assert payload["moves"] == ["e2e4", "e7e5"]
    # Wall time varies; every other response field must survive the witness.
    assert payload["search"].pop("request_ms") >= 0
    return payload


def assert_default_http_reuse(replies, expected, children):
    assert replies == [expected, expected]
    assert len(children) == 1, "default HTTP search recreated the import process"


def test_default_http_search_reuses_recycles_and_cancels_worker(owner, monkeypatch):
    from flaskapp.flask_app import create_app

    worker, children, _ = owner
    # Isolate the module singleton; leave create_app's default SEARCH untouched.
    monkeypatch.setattr(module, "_worker", worker)
    monkeypatch.setattr(module, "MAX_WORKER_REQUESTS", 2)
    client = create_app({"TESTING": True}).test_client()
    replies = [default_http_reply(client) for _ in range(2)]
    assert_default_http_reuse(replies, replies[0], children)
    assert children[0].poll() is None
    assert client.post("/api/move", json={"moves": ["e2e5"]}).status_code == 400
    assert len(children) == 1

    assert default_http_reply(client) == replies[0]
    assert len(children) == 2 and children[0].poll() is not None
    assert children[1].poll() is None
    worker.cancel()
    assert children[1].poll() is not None
    assert default_http_reply(client) == replies[0]
    assert len(children) == 3 and children[2].poll() is None


def test_default_http_reuse_guard_detects_per_request_worker(owner, monkeypatch):
    from flaskapp import flask_app

    worker, children, _ = owner
    monkeypatch.setattr(module, "_worker", worker)
    client = flask_app.create_app({"TESTING": True}).test_client()
    replies = [default_http_reply(client) for _ in range(2)]
    assert_default_http_reuse(replies, replies[0], children)
    worker.cancel()
    previous_children = len(children)

    def per_request_search(*args, **kwargs):
        # Same real owner/IPC, but the wrong lifetime at the default HTTP boundary.
        fresh = EngineWorker()
        try:
            return fresh.search(*args, **kwargs)
        finally:
            fresh.close()

    monkeypatch.setattr(flask_app, "search", per_request_search)
    broken = flask_app.create_app({"TESTING": True}).test_client()
    repeated = [default_http_reply(broken) for _ in range(2)]
    assert repeated == replies
    with pytest.raises(AssertionError, match="default HTTP search recreated the import process"):
        assert_default_http_reuse(repeated, replies[0], children[previous_children:])
    assert len(children) == previous_children + 2
    assert all(child.poll() is not None for child in children)


@pytest.mark.parametrize("game", ["chess", "checkers"])
@pytest.mark.parametrize("budget", [None, True, 500.0, "500", 1000, 500])
def test_worker_ipc_validates_budget_before_fake_recommendation(game, budget):
    script = """
from flaskapp import search_worker as w
w.preload = lambda: None
w.recommend = lambda *a, **kw: {'move': 'e7e5', 'tree_branch_limit': kw['search_budget']}
w.main()
"""
    result = subprocess.run(
        [sys.executable, "-u", "-c", script],
        input=json.dumps({"game": game, "moves": [], "search_budget": budget}) + "\n",
        capture_output=True,
        text=True,
        timeout=3,
    )
    frames = [json.loads(line) for line in result.stdout.splitlines()]
    assert frames[0]["status"] == "ready"
    if type(budget) is int and budget in QUALIFIED_SEARCH_BUDGETS[game]:
        assert result.returncode == 0
        assert frames[1]["tree_branch_limit"] == budget
    else:
        assert result.returncode != 0 and len(frames) == 1
        assert "search_budget" in result.stderr


def test_requested_budget_reaches_released_chess_stopping_criterion(monkeypatch):
    from dataclasses import make_dataclass
    from types import SimpleNamespace

    from flaskapp import search_worker

    stopping = make_dataclass("Stopping", ["tree_branch_limit"])(500)
    bundle = make_dataclass("Bundle", ["model_bundle"])(None)
    board = make_dataclass("Board", ["neural_nets_model_and_architecture"])(bundle)
    master = SimpleNamespace(board_evaluator=board, oracle_evaluation=True)
    args = SimpleNamespace(
        oracle_play=True,
        main_move_selector=SimpleNamespace(
            evaluator_args=SimpleNamespace(master_board_evaluator=master),
            anemone_args=SimpleNamespace(stopping_criterion=stopping),
        ),
    )
    calls = []

    def factory(**options):
        calls.append(options)
        return SimpleNamespace(select_move=lambda **kw: SimpleNamespace(recommended_name="e7e5"))

    modules = {
        "chipiron.players.player_ids": SimpleNamespace(
            PlayerConfigTag=SimpleNamespace(CHIPIRON=SimpleNamespace(get_players_args=lambda: args))
        ),
        "chipiron.scripts.chipiron_args": SimpleNamespace(ImplementationArgs=SimpleNamespace),
        "chipiron.models.model_bundle": SimpleNamespace(ModelBundleRef=SimpleNamespace),
        "chipiron.environments.chess.players.factory.factory": SimpleNamespace(
            create_chess_player=factory
        ),
    }
    for name, value in modules.items():
        monkeypatch.setitem(sys.modules, name, value)
    monkeypatch.setattr(search_worker, "build_identity", lambda: None)
    monkeypatch.setattr(search_worker, "verify_model", lambda: {"weights_file": "fixture"})
    monkeypatch.setattr(
        search_worker,
        "build_position",
        lambda *_: SimpleNamespace(
            response=lambda: {"outcome": None},
            snapshot=lambda: "fixture-state",
            legal=lambda: [{"name": "e7e5"}],
        ),
    )
    monkeypatch.setitem(QUALIFIED_SEARCH_BUDGETS, "chess", (500, 1000))
    reply = search_worker.recommend("chess", ["e2e4"], search_budget=1000)
    assert reply["tree_branch_limit"] == 1000
    assert (
        calls[0]["args"].main_move_selector.anemone_args.stopping_criterion.tree_branch_limit
        == 1000
    )
    assert calls[0]["args"].oracle_play is False and master.oracle_evaluation is False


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
