"""Exercise the tracked workflow with an offline interpreter of its small DSL subset.

HTTP, logging and time are explicit fakes. This tests decisions and emitted
requests; deploying with the real Workflows compiler remains a separate check.
"""

import copy
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

SOURCE = Path(__file__).resolve().parents[1] / "deploy" / "preview-supervisor.yaml"
WORKFLOW = yaml.safe_load(SOURCE.read_text())
NOW = 1_800_000_000
SERVICE_URL = (
    "https://run.googleapis.com/v2/projects/chipironchess/locations/europe-west1/services/chipiron"
)
METRICS_URL = "https://monitoring.googleapis.com/v3/projects/chipironchess/timeSeries"
PREVIEW_URL = "https://w-preview---chipiron.example.run.app"
REVISION_TYPE = "TRAFFIC_TARGET_ALLOCATION_TYPE_REVISION"


class Fields(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error


def fields(value):
    if isinstance(value, dict):
        return Fields({key: fields(item) for key, item in value.items()})
    if isinstance(value, list):
        return [fields(item) for item in value]
    return value


class Failure(Exception):
    def __init__(self, value):
        self.value = fields(value)
        super().__init__(str(value))


class Returned(BaseException):
    def __init__(self, value):
        self.value = value


class Jump(BaseException):
    def __init__(self, name):
        self.name = name


class Workflow:
    """Interpret only syntax used here; every unknown operation fails locally."""

    def __init__(self, **handlers):
        self.handlers = handlers
        self.now = NOW
        self.logs = []
        self.calls = []
        self.steps = 0

    def evaluate(self, value, env):
        if isinstance(value, dict):
            return fields({key: self.evaluate(item, env) for key, item in value.items()})
        if isinstance(value, list):
            return [self.evaluate(item, env) for item in value]
        if not isinstance(value, str) or not value.startswith("${"):
            return value
        expression = value[2:-1]
        expression = re.sub(r"\b(true|false|null)\b", lambda m: m[0].title(), expression)
        expression = expression.replace("Null", "None").replace("if(", "choose(")
        scope = {
            "default": lambda value, fallback: fallback if value is None else value,
            "choose": lambda condition, yes, no: yes if condition else no,
            "double": float,
            "math": SimpleNamespace(min=min, max=max),
            "len": len,
            "map": SimpleNamespace(get=lambda value, key: value.get(key)),
            "list": SimpleNamespace(concat=lambda value, item: [*value, item]),
            "text": SimpleNamespace(
                match_regex=lambda value, pattern: bool(re.search(pattern, value))
            ),
            "sys": SimpleNamespace(now=lambda: self.now),
            "time": SimpleNamespace(
                format=lambda value: datetime.fromtimestamp(value, UTC).isoformat(),
            ),
        }
        return fields(eval(expression, {"__builtins__": {}}, scope | env))

    def call(self, name, args=None):
        args = fields(args or {})
        if name in self.handlers:
            return fields(self.handlers[name](**args))
        if name in WORKFLOW:
            try:
                self.sequence(WORKFLOW[name]["steps"], args)
            except Returned as result:
                return result.value
            return None
        self.calls.append((name, copy.deepcopy(args)))
        if name == "sys.sleep":
            self.now += args["seconds"]
            return None
        if name == "sys.log":
            self.logs.append(copy.deepcopy(args))
            return None
        pytest.fail(f"Unexpected external call: {name} {args}")

    def sequence(self, steps, env):
        positions = {next(iter(step)): index for index, step in enumerate(steps)}
        assert len(positions) == len(steps), "Duplicate step name"
        position = 0
        while position < len(steps):
            self.steps += 1
            assert self.steps < 40000, "Unexpected unbounded workflow loop"
            try:
                self.action(next(iter(steps[position].values())), env)
            except Jump as jump:
                if jump.name not in positions:
                    raise
                position = positions[jump.name]
                continue
            position += 1

    def action(self, body, env):
        if "try" in body:
            attempts = 0
            while True:
                try:
                    self.action(body["try"], env)
                    break
                except Exception as error:
                    failure = error.value if isinstance(error, Failure) else {"message": str(error)}
                    retry = body.get("retry")
                    if retry:
                        assert retry["predicate"] == "${http.default_retry_predicate}"
                        if (
                            failure.get("code") in (429, 502, 503, 504)
                            and attempts < retry["max_retries"]
                        ):
                            backoff = retry["backoff"]
                            self.now += min(
                                backoff["max_delay"],
                                backoff["initial_delay"] * backoff["multiplier"] ** attempts,
                            )
                            attempts += 1
                            continue
                    if "except" not in body:
                        raise
                    handler = body["except"]
                    env[handler["as"]] = fields(failure)
                    self.sequence(handler["steps"], env)
                    break
        elif "steps" in body:
            self.sequence(body["steps"], env)
        elif "assign" in body:
            for assignment in body["assign"]:
                for name, value in assignment.items():
                    env[name] = self.evaluate(value, env)
        elif "call" in body:
            result = self.call(body["call"], self.evaluate(body.get("args", {}), env))
            if "result" in body:
                env[body["result"]] = result
        elif "switch" in body:
            for branch in body["switch"]:
                if self.evaluate(branch["condition"], env):
                    self.action(
                        {key: value for key, value in branch.items() if key != "condition"}, env
                    )
                    break
        elif "for" in body:
            loop = body["for"]
            for value in self.evaluate(loop["in"], env):
                env[loop["value"]] = value
                self.sequence(loop["steps"], env)
        elif "return" in body:
            raise Returned(self.evaluate(body["return"], env))
        elif "raise" in body:
            raise Failure(self.evaluate(body["raise"], env))
        elif set(body) != {"next"}:
            pytest.fail(f"Unsupported workflow operation: {body}")
        if "next" in body:
            raise Jump(body["next"])


def identity():
    return {
        "candidate_revision": "chipiron-w-10-20-1",
        "baseline_revision": "chipiron-00010-97v",
        "website_commit": "a" * 40,
        "engine_version": "0.3.0",
        "engine_wheel_sha256": "b" * 64,
        "model_id": "VictorGabillon/chipiron/prelu_no_bug@" + "c" * 40,
        "started_at": NOW,
        "expires_at": NOW + 86400,
    }


def service(*, active=True):
    baseline = {"type": REVISION_TYPE, "revision": identity()["baseline_revision"], "percent": 100}
    targets = [baseline]
    if active:
        targets += [
            {
                "type": REVISION_TYPE,
                "revision": "chipiron-other-owner",
                "tag": "other",
                "percent": 0,
            },
            {
                "type": REVISION_TYPE,
                "revision": identity()["candidate_revision"],
                "tag": "w-preview",
                "percent": 0,
            },
        ]
    statuses = copy.deepcopy(targets)
    for target in statuses:
        if target.get("tag") == "w-preview":
            target["uri"] = PREVIEW_URL
    return {"etag": "etag-1", "traffic": targets, "trafficStatuses": statuses}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("candidate_revision", "chipiron-foreign"),
        ("baseline_revision", "chipiron-w-10-20-1"),
        ("website_commit", "main"),
        ("engine_version", "0.4.0rc1"),
        ("engine_wheel_sha256", "b" * 63),
        ("model_id", "VictorGabillon/chipiron/prelu_no_bug@main"),
        ("started_at", NOW - 301),
        ("started_at", NOW + 61),
        ("expires_at", NOW),
        ("expires_at", NOW + 86401),
    ],
)
def test_refuse_unbound_identity_or_window(key, value):
    args = identity() | {key: value}
    with pytest.raises(Failure):
        Workflow().call("validate_input", {"input": args, "now": NOW})


def test_accept_bound_identity_and_initial_latest_without_tag():
    workflow = Workflow()
    assert workflow.call("validate_input", {"input": identity(), "now": NOW}) is True
    current = service(active=False)
    current["traffic"] = [{"type": "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST", "percent": 100}]
    assert workflow.call("inspect_service", {"service": current, "input": identity()}) == {
        "state": "absent"
    }
    assert workflow.calls == []


def test_cleanup_plan_preserves_baseline_and_unrelated_tag_exactly():
    current = service()
    plan = Workflow().call("inspect_service", {"service": current, "input": identity()})
    assert plan == {
        "state": "active",
        "url": PREVIEW_URL,
        "etag": current["etag"],
        "traffic": current["traffic"][:2],
    }


@pytest.mark.parametrize(
    "change",
    ["foreign_tag", "nonzero_tag", "duplicate_tag", "drift", "latest", "url", "etag"],
)
def test_refuse_cleanup_ambiguity(change):
    current = service()
    if change == "foreign_tag":
        current["trafficStatuses"][-1]["revision"] = "chipiron-foreign"
    elif change == "nonzero_tag":
        current["traffic"][-1]["percent"] = 1
    elif change == "duplicate_tag":
        current["traffic"].append(copy.deepcopy(current["traffic"][-1]))
    elif change == "drift":
        current["trafficStatuses"][0]["revision"] = "chipiron-foreign"
    elif change == "latest":
        current["traffic"][0]["type"] = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    elif change == "url":
        current["trafficStatuses"][-1]["uri"] = "https://attacker.example"
    elif change == "etag":
        current.pop("etag")
    with pytest.raises(Failure):
        Workflow().call("inspect_service", {"service": current, "input": identity()})


def test_promoted_candidate_is_never_modified():
    current = service()
    current["trafficStatuses"][0]["revision"] = identity()["candidate_revision"]
    workflow = Workflow(read_service=lambda: current)
    assert workflow.call("close_preview", {"input": identity()}) == {
        "status": "promoted",
        "production_changed": False,
    }
    assert workflow.calls == []


def test_conflicting_patch_rereads_etag_and_preserves_concurrent_unrelated_tag():
    current = service()
    patches = []

    def patch(**request):
        patches.append(copy.deepcopy(request))
        assert request["query"] == {"updateMask": "traffic"}
        assert request["url"] == SERVICE_URL
        if len(patches) == 1:
            current["etag"] = "etag-2"
            current["traffic"][1]["tag"] = "other-updated"
            raise Failure({"code": 409})
        assert request["body"]["etag"] == "etag-2"
        current["traffic"] = request["body"]["traffic"]
        current["trafficStatuses"] = copy.deepcopy(current["traffic"])
        return {"body": {"name": "operation"}}

    workflow = Workflow(read_service=lambda: copy.deepcopy(current), **{"http.patch": patch})
    result = workflow.call("close_preview", {"input": identity()})
    assert result["status"] == "absent"
    assert len(patches) == 2
    assert patches[1]["body"]["traffic"] == [
        service()["traffic"][0],
        service()["traffic"][1] | {"tag": "other-updated"},
    ]
    assert workflow.now == NOW + 10


def test_service_get_retries_transient_failure_with_bounded_policy():
    calls = []

    def get(**request):
        calls.append(request)
        if len(calls) < 3:
            raise Failure({"code": 503})
        return {"body": service()}

    workflow = Workflow(**{"http.get": get})
    assert workflow.call("read_service") == service()
    assert len(calls) == 3
    assert all(call["timeout"] == 10 and call["url"] == SERVICE_URL for call in calls)
    assert workflow.now == NOW + 2.25


def test_metrics_sum_daily_points_and_check_bounded_raw_freshness():
    requests = []

    def get(**request):
        requests.append(request)
        if request["query"]["pageSize"] == 1:
            return {"body": {"timeSeries": [{"points": [{}]}], "nextPageToken": "more"}}
        return {
            "body": {
                "timeSeries": [
                    {"points": [{"value": {"doubleValue": 12.5}}]},
                    {"points": [{"value": {"int64Value": "7"}}]},
                ]
            }
        }

    workflow = Workflow(**{"http.get": get})
    workflow.now += 1200
    result = workflow.call("metric_total", {"input": identity(), "metric": "request_count"})
    assert result == {"total": 19.5, "fresh": True}
    aggregate, recent = [request["query"] for request in requests]
    assert aggregate["aggregation.alignmentPeriod"] == "86400s"
    assert aggregate["aggregation.crossSeriesReducer"] == "REDUCE_SUM"
    assert recent["pageSize"] == 1
    assert not any(key.startswith("aggregation.") for key in recent)
    assert datetime.fromisoformat(recent["interval.startTime"]).timestamp() == NOW + 300
    assert all(request["url"] == METRICS_URL for request in requests)
    assert 'resource.labels.revision_name="chipiron-w-10-20-1"' in aggregate["filter"]
    assert recent["filter"] == aggregate["filter"]


def test_metrics_refuse_truncated_totals():
    workflow = Workflow(**{"http.get": lambda **_: {"body": {"nextPageToken": "more"}}})
    with pytest.raises(Failure, match="pagination"):
        workflow.call("metric_total", {"input": identity(), "metric": "request_count"})


class Preview:
    """Fake external resources for end-to-end decisions through the actual YAML."""

    def __init__(self, *, active=True, expires=86400):
        self.service = service(active=active)
        self.args = identity() | {"expires_at": NOW + expires}
        self.version = self.args | {"revision": self.args["candidate_revision"]}
        self.usage = 1.0
        self.fresh = True
        self.patches = []
        self.preflights = []
        self.remove_at = None
        self.fail_url = None
        self.workflow = Workflow(**{"http.get": self.get, "http.patch": self.patch})

    def get(self, **request):
        url = request["url"]
        if self.fail_url == url:
            raise Failure({"code": 503, "message": "simulated external failure"})
        if url == SERVICE_URL:
            if self.remove_at and self.workflow.now >= self.remove_at:
                self.service = service(active=False)
            return {"body": copy.deepcopy(self.service)}
        if url == METRICS_URL:
            body = {"timeSeries": [{"points": [{"value": {"doubleValue": self.usage}}]}]}
            if request["query"]["pageSize"] == 1 and not self.fresh:
                body = {}
            return {"body": body}
        if url == PREVIEW_URL + "/healthz":
            raise Failure({"code": 404, "message": "reserved edge path"})
        if url == PREVIEW_URL + "/version":
            return {"body": self.version}
        pytest.fail(f"Unexpected HTTP GET {request}")

    def patch(self, **request):
        if request["query"].get("validateOnly"):
            self.preflights.append(copy.deepcopy(request))
            assert request["query"] == {
                "updateMask": "traffic,template.serviceAccount",
                "validateOnly": True,
            }
            assert request["body"]["template"] == {
                "serviceAccount": "website-runtime@chipironchess.iam.gserviceaccount.com"
            }
            assert request["body"]["traffic"] == self.service["traffic"]
            assert request["body"]["etag"] == self.service["etag"]
            return {"body": {"name": "validated-operation"}}
        self.patches.append(copy.deepcopy(request))
        assert request["url"] == SERVICE_URL
        assert request["query"] == {"updateMask": "traffic"}
        assert request["body"]["etag"] == self.service["etag"]
        self.service["traffic"] = request["body"]["traffic"]
        self.service["trafficStatuses"] = copy.deepcopy(self.service["traffic"])
        return {"body": {"name": "operation"}}

    def run(self):
        return self.workflow.call("main", {"args": self.args})


def test_missing_preview_finishes_after_15_minutes_without_mutation():
    preview = Preview(active=False)
    preview.service["traffic"] = [{"type": "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST", "percent": 100}]
    assert preview.run()["status"] == "preview_never_appeared"
    assert preview.workflow.now == NOW + 900
    assert preview.patches == []
    assert len(preview.preflights) == 1
    assert preview.workflow.logs[-1]["severity"] == "NOTICE"


def test_missing_cleanup_permission_fails_preflight_before_waiting_or_mutation():
    preview = Preview(active=False)

    def forbidden(**request):
        assert request["query"]["validateOnly"] is True
        raise Failure({"code": 403})

    preview.workflow.handlers["http.patch"] = forbidden
    result = preview.run()
    assert result["status"] == "failed"
    assert result["cleanup"]["status"] == "absent"
    assert preview.workflow.now == NOW
    assert preview.patches == []
    assert preview.workflow.logs[-1]["severity"] == "ERROR"


def test_stuck_reconciliation_cannot_skip_observation_until_expiry():
    preview = Preview()
    original_get = preview.get

    def get(**request):
        if request["url"] == SERVICE_URL and preview.workflow.now >= NOW + 300:
            preview.service["reconciling"] = True
        return original_get(**request)

    preview.workflow.handlers["http.get"] = get
    with pytest.raises(Failure, match="bounded retries"):
        preview.run()
    assert preview.workflow.now == NOW + 660
    assert preview.patches == []
    terminal = preview.workflow.logs[-1]
    assert terminal["severity"] == "ERROR"
    assert "five minutes" in terminal["data"]["failure"]["failure"]


def test_external_tag_removal_stops_without_mutation():
    preview = Preview()
    preview.remove_at = NOW + 300
    result = preview.run()
    assert result["status"] == "tag_removed_externally"
    assert result["observations"] == 1
    assert preview.patches == []
    assert preview.workflow.logs[-1]["severity"] == "NOTICE"


def test_expiry_removes_only_preview_and_emits_completion_evidence():
    preview = Preview(expires=60)
    result = preview.run()
    assert result["status"] == "absolute_24h_expiry"
    assert preview.patches[0]["body"]["traffic"] == service()["traffic"][:2]
    assert len(preview.patches) == 1
    terminal = preview.workflow.logs[-1]
    assert terminal["severity"] == "NOTICE"
    assert terminal["data"]["website_commit"] == preview.args["website_commit"]
    assert terminal["data"]["duration_seconds"] == 5
    assert terminal["data"]["result"]["cleanup"]["production_changed"] is False


@pytest.mark.parametrize("cause", ["identity", "missing_metrics", "metric_api", "health", "budget"])
def test_guard_failure_closes_preview_and_logs_cost_and_observations(cause):
    preview = Preview()
    if cause == "identity":
        preview.version["website_commit"] = "d" * 40
    elif cause == "missing_metrics":
        preview.fresh = False
    elif cause == "metric_api":
        preview.fail_url = METRICS_URL
    elif cause == "health":
        preview.fail_url = PREVIEW_URL + "/version"
    else:
        preview.usage = 50000
    result = preview.run()
    assert result["status"] == ("conservative_eur3_threshold" if cause == "budget" else "failed")
    assert len(preview.patches) == 1
    terminal = preview.workflow.logs[-1]
    assert terminal["severity"] == "ERROR"
    evidence = terminal["data"]["result" if cause == "budget" else "failure"]
    assert evidence["observations"] >= 1
    assert evidence["estimated_eur"] >= 0.50
    assert terminal["data"]["engine_wheel_sha256"] == preview.args["engine_wheel_sha256"]


def test_foreign_tag_is_never_removed_and_logs_unresolved_cleanup():
    preview = Preview()
    preview.service["trafficStatuses"][-1]["revision"] = "chipiron-foreign"
    with pytest.raises(Failure, match="different owner"):
        preview.run()
    assert preview.patches == []
    terminal = preview.workflow.logs[-1]
    assert terminal["severity"] == "ERROR"
    assert terminal["data"]["reason"] == "supervision_and_cleanup_failed"
    assert terminal["data"]["failure"]["observations"] == 0


def test_normal_24_hour_supervision_has_bounded_execution_work():
    preview = Preview()
    result = preview.run()
    assert result["status"] == "absolute_24h_expiry"
    assert result["observations"] == 288
    assert preview.workflow.now <= NOW + 86400
    assert len(preview.patches) == 1
    assert preview.workflow.steps < 25000


@pytest.mark.parametrize("mode", ["transient", "persistent", "after_ready", "forbidden"])
def test_initial_edge_propagation_grace_never_hides_a_later_failure(mode):
    preview = Preview()
    original = preview.get

    def get(**request):
        age = preview.workflow.now - NOW
        if request["url"] == PREVIEW_URL + "/version" and (
            mode in ("persistent", "forbidden")
            or (mode == "transient" and age < 45)
            or (mode == "after_ready" and age >= 300)
        ):
            raise Failure({"code": 403 if mode == "forbidden" else 404})
        return original(**request)

    preview.workflow.handlers["http.get"] = get
    if mode == "transient":
        preview.remove_at = NOW + 300
        result = preview.run()
        assert result["status"] == "tag_removed_externally"
        assert not preview.patches
    else:
        result = preview.run()
        assert result["status"] == "failed"
        assert len(preview.patches) == 1
        assert (
            preview.workflow.now
            == NOW + {"persistent": 125, "after_ready": 305, "forbidden": 5}[mode]
        )
