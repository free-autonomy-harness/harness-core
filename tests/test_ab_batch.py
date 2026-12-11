from __future__ import annotations

import json
import sys
import tempfile
import unittest
from collections import deque
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ab_batch  # noqa: E402
from scripts.common import HarnessError  # noqa: E402

CORE = "o/harness-core"
WORK = "o/harness-work"
TARGET_REPO = "o/harness-fain"


class FakeGitHub:
    """Минимальный фейк GitHub API для ab_batch."""

    def __init__(self) -> None:
        self.variables: dict[tuple[str, str], str] = {}
        self.var_calls: list[tuple[str, str, str | None]] = []
        self.runs: dict[int, dict] = {}
        self.workflows: dict[tuple[str, str], list[int]] = {}
        self.run_seq = 1000
        self.pr_seq = 700
        self.prs: dict[str, int] = {}
        self.agent_conclusions: deque[str] = deque()
        self.publish_conclusion = "success"
        self.fail_preflight = False
        self.fail_dispatch: set[str] = set()  # workflow filenames, которые бросают HarnessError
        self.artifacts: dict[int, dict] = {}
        self.dispatch_log: list[dict] = []
        self.default_branch_name = "main"

    # variables
    def get_variable(self, repo, name):
        return self.variables.get((repo, name))

    def set_variable(self, repo, name, value):
        self.var_calls.append(("set", f"{repo}:{name}", value))
        self.variables[(repo, name)] = value

    def delete_variable(self, repo, name):
        self.var_calls.append(("delete", f"{repo}:{name}", None))
        self.variables.pop((repo, name), None)

    # repos
    def default_branch(self, repo):
        return self.default_branch_name

    def branch_sha(self, repo, branch):
        assert branch == "main"
        return "a" * 40

    # actions
    def _new_run(self, repo, workflow, inputs):
        self.run_seq += 1
        run_id = self.run_seq
        issue = int(inputs.get("issue") or 0)
        if workflow == "check-models.yml":
            conclusion = "failure" if self.fail_preflight else "success"
        elif workflow == "agent.yml":
            conclusion = self.agent_conclusions.popleft() if self.agent_conclusions else "success"
        else:
            conclusion = self.publish_conclusion
        run = {
            "id": run_id,
            "status": "completed",
            "conclusion": conclusion,
            "created_at": "2026-12-11T00:00:00Z",
            "updated_at": "2026-12-11T00:01:40Z",
            "head_sha": "a" * 40,
        }
        self.runs[run_id] = run
        self.workflows.setdefault((repo, workflow), []).append(run_id)
        if workflow == "agent.yml" and issue:
            self.prs[f"harness/issue-{issue}-{run_id}"] = self.pr_seq
            self.pr_seq += 1
        return run_id

    def dispatch_workflow(self, repo, workflow, ref, inputs):
        if workflow in self.fail_dispatch:
            raise HarnessError(f"dispatch failed for {workflow}")
        run_id = self._new_run(repo, workflow, inputs)
        self.dispatch_log.append(
            {"repo": repo, "workflow": workflow, "ref": ref, "inputs": dict(inputs),
             "run_id": run_id, "variables": dict(self.variables)}
        )

    def get(self, path, **kwargs):
        if "/actions/workflows/" in path and path.endswith("/runs?event=workflow_dispatch&per_page=20"):
            repo = path.split("/repos/")[1].split("/actions/workflows/")[0]
            workflow = path.split("/actions/workflows/")[1].split("/runs")[0]
            ids = self.workflows.get((repo, workflow), [])
            return {"workflow_runs": [self.runs[i] for i in reversed(ids)]}
        raise AssertionError(f"unexpected GET {path}")

    def get_workflow_run(self, repo, run_id):
        return dict(self.runs[int(run_id)])

    # artifacts
    def download_artifact_named(self, repo, run_id, name, dest):
        dest = Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        payload = self.artifacts.get(int(run_id))
        if payload is None:
            raise HarnessError(f"artifact {name} for run {run_id} not found")
        for filename, content in payload.items():
            (dest / filename).write_text(content, encoding="utf-8")
        return dest

    # pulls
    def list_pulls(self, repo, *, state="open", head=None, base=None):
        return [
            {"number": number, "head": {"ref": branch}, "base": {"ref": base or "main"}}
            for branch, number in self.prs.items()
        ]


def make_meta(*, error=None, wall=100.0, attempts=1):
    attempts_list = [{"kind": "preflight", "duration_s": 1.0}]
    for _ in range(attempts):
        attempts_list.append({"kind": "route", "duration_s": wall, "error": error})
    meta = {"status": "success" if not error else "failed", "attempts": attempts_list}
    if error:
        meta["error"] = error
    return json.dumps(meta)


def fake_artifact(meta: str, lessons: int = 2, cost: float = 0.01) -> dict[str, str]:
    return {
        "meta.json": meta,
        "memory.json": json.dumps({"enabled": True, "lesson_ids": [f"l{i}" for i in range(lessons)]}),
        "usage-glm.json": json.dumps({"route": "glm", "api_calls": 3, "input_tokens": 100,
                                      "output_tokens": 50, "estimated_cost_usd": cost}),
    }


def make_config(tmpdir: str, pairs, **overrides):
    cfg = {
        "pairs": pairs,
        "target": "fain",
        "target_repo": TARGET_REPO,
        "issue_repo": CORE,
        "work_repo": WORK,
        "model_route": "glm-5.3-flash-nvidia",
        "chain": list(ab_batch.DEFAULT_CHAIN),
        "dry_run": True,
        "max_pairs": None,
        "report": str(Path(tmpdir) / "ab_batch_report.json"),
        "poll_interval": 0,
        "run_timeout": 60,
        "publish_timeout": 60,
        "preflight_timeout": 60,
        "skip_preflight": False,
    }
    cfg.update(overrides)
    return cfg


PAIRS = [
    {"pair": "pair11", "baseline": 46, "retrieved": 47},
    {"pair": "pair12", "baseline": 70, "retrieved": 71},
]


def run_batch(fake: FakeGitHub, cfg: dict):
    with mock.patch("time.sleep", lambda *_: None):
        return ab_batch.Batch(fake, cfg).run()


class ParseTest(unittest.TestCase):
    def test_parse_pairs_spec(self):
        self.assertEqual(
            ab_batch.parse_pairs_spec("pair11=46:47, pair12=70:71"),
            [{"pair": "pair11", "baseline": 46, "retrieved": 47},
             {"pair": "pair12", "baseline": 70, "retrieved": 71}],
        )

    def test_parse_pairs_spec_rejects_garbage(self):
        with self.assertRaises(HarnessError):
            ab_batch.parse_pairs_spec("pair11=46")

    def test_disabled_routes_pin(self):
        disabled = ab_batch.disabled_routes(ab_batch.DEFAULT_CHAIN, "glm-5.3-flash-nvidia")
        self.assertNotIn("glm-5.3-flash-nvidia", disabled.split(","))
        self.assertEqual(len(disabled.split(",")), len(ab_batch.DEFAULT_CHAIN) - 1)

    def test_disabled_routes_unknown_pin_fails(self):
        with self.assertRaises(HarnessError):
            ab_batch.disabled_routes(ab_batch.DEFAULT_CHAIN, "nope")

    def test_load_pairs_file_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.yml"
            path.write_text(
                "target: fain\nmodel_route: glm-5.3-flash-nvidia\npairs:\n  - {pair: pair11, baseline: 46, retrieved: 47}\n",
                encoding="utf-8",
            )
            pairs, defaults = ab_batch.load_pairs_file(path)
        self.assertEqual(pairs, [{"pair": "pair11", "baseline": 46, "retrieved": 47}])
        self.assertEqual(defaults["target"], "fain")


class BatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = FakeGitHub()

    def good_artifacts(self):
        # run ids назначаются по порядку: 1001 preflight, 1002 agent baseline, 1003 publish,
        # 1004 agent retrieved, 1005 publish ...
        for run_id in (1002, 1004, 1006, 1008):
            self.fake.artifacts[run_id] = fake_artifact(make_meta())

    def test_happy_path_order_and_variables(self):
        self.good_artifacts()
        self.fake.variables[(CORE, "HARNESS_DRY_RUN")] = "false"  # до батча было false
        cfg = make_config(self.tmp.name, PAIRS[:1])
        report = run_batch(self.fake, cfg)

        self.assertEqual(report["status"], "completed")
        calls = [(c["workflow"], c["inputs"].get("memory_mode") or c["inputs"].get("mode")) for c in self.fake.dispatch_log]
        self.assertEqual(
            calls,
            [
                ("check-models.yml", "preflight"),
                ("agent.yml", "baseline"),
                ("publish.yml", None),
                ("agent.yml", "retrieved"),
                ("publish.yml", None),
            ],
        )
        agent_calls = [c for c in self.fake.dispatch_log if c["workflow"] == "agent.yml"]
        self.assertEqual(agent_calls[0]["inputs"]["issue"], 46)
        self.assertEqual(agent_calls[0]["inputs"]["base_sha"], "a" * 40)
        self.assertEqual(agent_calls[0]["inputs"]["issue_repo"], CORE)
        self.assertEqual(agent_calls[0]["inputs"]["target_repo"], TARGET_REPO)
        self.assertEqual(agent_calls[1]["inputs"]["issue"], 47)
        for call in agent_calls:
            self.assertEqual(call["inputs"]["memory_mode"], call["inputs"].get("memory_mode"))
        # publish: dry-run, force_merge=false, тот же run_id что и agent
        publish_calls = [c for c in self.fake.dispatch_log if c["workflow"] == "publish.yml"]
        self.assertEqual([c["inputs"]["force_merge"] for c in publish_calls], ["false", "false"])
        self.assertEqual(publish_calls[0]["inputs"]["run_id"], str(agent_calls[0]["run_id"]))
        # переменные выставлены на время прогона и восстановлены после
        self.assertEqual(self.fake.variables[(CORE, "HARNESS_DRY_RUN")], "false")
        self.assertNotIn((WORK, "HERMES_DISABLED_ROUTES"), self.fake.variables)
        # во время прогона были выставлены правильные значения
        agent0 = self.fake.dispatch_log[1]
        self.assertEqual(agent0["variables"][(CORE, "HARNESS_DRY_RUN")], "true")
        pin = agent0["variables"][(WORK, "HERMES_DISABLED_ROUTES")]
        self.assertNotIn("glm-5.3-flash-nvidia", pin.split(","))
        self.assertIn("kimi-k31-pro-nvidia", pin.split(","))
        # отчёт содержит метрики
        pair = report["pairs"][0]
        self.assertEqual(pair["status"], "done")
        self.assertEqual(pair["baseline"]["status"], "success")
        self.assertEqual(pair["retrieved"]["status"], "success")
        self.assertEqual(pair["baseline"]["lessons"], 2)
        self.assertEqual(pair["baseline"]["cost_usd"], 0.01)
        self.assertTrue(pair["baseline"]["pr"])
        self.assertEqual(pair["base_sha"], "a" * 40)

    def test_variables_restored_on_dispatch_error(self):
        self.fake.variables[(CORE, "HARNESS_DRY_RUN")] = "false"
        self.fake.variables[(WORK, "HERMES_DISABLED_ROUTES")] = "kimi-k31-pro-nvidia"
        self.fake.fail_dispatch.add("agent.yml")
        cfg = make_config(self.tmp.name, PAIRS[:1])
        report = run_batch(self.fake, cfg)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(self.fake.variables[(CORE, "HARNESS_DRY_RUN")], "false")
        self.assertEqual(self.fake.variables[(WORK, "HERMES_DISABLED_ROUTES")], "kimi-k31-pro-nvidia")

    def test_variables_deleted_when_absent_before(self):
        cfg = make_config(self.tmp.name, PAIRS[:1])
        self.good_artifacts()
        run_batch(self.fake, cfg)
        self.assertNotIn((CORE, "HARNESS_DRY_RUN"), self.fake.variables)
        self.assertNotIn((WORK, "HERMES_DISABLED_ROUTES"), self.fake.variables)

    def test_preflight_failure_stops_before_any_agent(self):
        self.fake.fail_preflight = True
        cfg = make_config(self.tmp.name, PAIRS[:1])
        report = run_batch(self.fake, cfg)
        self.assertEqual(report["status"], "preflight_failed")
        self.assertFalse(any(c["workflow"] == "agent.yml" for c in self.fake.dispatch_log))
        # переменные не выставлялись
        self.assertEqual(self.fake.variables, {})

    def test_agent_failure_stops_batch_and_pair_not_counted(self):
        self.fake.agent_conclusions.append("failure")  # baseline упадёт
        self.fake.artifacts[1002] = fake_artifact(make_meta(error="boom"))
        cfg = make_config(self.tmp.name, PAIRS)  # две пары
        report = run_batch(self.fake, cfg)
        self.assertEqual(report["status"], "failed")
        pair11 = next(p for p in report["pairs"] if p["pair"] == "pair11")
        self.assertEqual(pair11["status"], "failed")
        # retrieved не запускался, pair12 не трогали
        agent_issues = [c["inputs"]["issue"] for c in self.fake.dispatch_log if c["workflow"] == "agent.yml"]
        self.assertEqual(agent_issues, [46])
        self.assertNotIn("pair12", [p["pair"] for p in report["pairs"] if p.get("status") == "done"])

    def test_provider_429_stops_batch_with_clear_status(self):
        self.fake.agent_conclusions.append("failure")
        self.fake.artifacts[1002] = fake_artifact(make_meta(error="HTTP 429 too many requests from provider"))
        cfg = make_config(self.tmp.name, PAIRS)
        report = run_batch(self.fake, cfg)
        self.assertEqual(report["status"], "provider_error")
        pair11 = next(p for p in report["pairs"] if p["pair"] == "pair11")
        self.assertEqual(pair11["status"], "provider_error")
        agent_issues = [c["inputs"]["issue"] for c in self.fake.dispatch_log if c["workflow"] == "agent.yml"]
        self.assertEqual(agent_issues, [46])

    def test_idempotent_skip_done_pairs(self):
        report_path = Path(self.tmp.name) / "ab_batch_report.json"
        report_path.write_text(json.dumps({
            "version": 1,
            "pairs": [
                {"pair": "pair11", "status": "done",
                 "baseline": {"status": "success", "run_id": 555},
                 "retrieved": {"status": "success", "run_id": 556}},
            ],
        }), encoding="utf-8")
        self.good_artifacts()
        cfg = make_config(self.tmp.name, PAIRS)
        report = run_batch(self.fake, cfg)
        dispatched_issues = [c["inputs"].get("issue") for c in self.fake.dispatch_log if c["workflow"] == "agent.yml"]
        self.assertEqual(dispatched_issues, [70, 71])  # pair11 пропущена целиком
        self.assertEqual(report["status"], "completed")

    def test_idempotent_resume_half_done_pair(self):
        report_path = Path(self.tmp.name) / "ab_batch_report.json"
        report_path.write_text(json.dumps({
            "version": 1,
            "pairs": [
                {"pair": "pair11", "status": "pending",
                 "base_sha": "b" * 40,
                 "baseline": {"status": "success", "run_id": 555},
                 "retrieved": None},
            ],
        }), encoding="utf-8")
        self.good_artifacts()
        cfg = make_config(self.tmp.name, [PAIRS[0]])
        report = run_batch(self.fake, cfg)
        agent_calls = [c for c in self.fake.dispatch_log if c["workflow"] == "agent.yml"]
        self.assertEqual([c["inputs"]["issue"] for c in agent_calls], [47])
        pair11 = report["pairs"][0]
        self.assertEqual(pair11["status"], "done")
        self.assertEqual(pair11["base_sha"], "b" * 40)  # base_sha не пересчитывается
        self.assertEqual(pair11["baseline"]["run_id"], 555)  # не перезапускался

    def test_max_pairs_limits_work(self):
        self.good_artifacts()
        cfg = make_config(self.tmp.name, PAIRS, max_pairs=1)
        report = run_batch(self.fake, cfg)
        self.assertEqual(report["status"], "partial")
        agent_issues = [c["inputs"]["issue"] for c in self.fake.dispatch_log if c["workflow"] == "agent.yml"]
        self.assertEqual(agent_issues, [46, 47])

    def test_no_dry_run_sets_false(self):
        self.good_artifacts()
        cfg = make_config(self.tmp.name, PAIRS[:1], dry_run=False)
        run_batch(self.fake, cfg)
        agent0 = next(c for c in self.fake.dispatch_log if c["workflow"] == "agent.yml")
        self.assertEqual(agent0["variables"][(CORE, "HARNESS_DRY_RUN")], "false")

    def test_report_file_written(self):
        self.good_artifacts()
        cfg = make_config(self.tmp.name, PAIRS[:1])
        run_batch(self.fake, cfg)
        data = json.loads(Path(cfg["report"]).read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["target"], "fain")
        self.assertIn("finished_at", data)


if __name__ == "__main__":
    unittest.main()
