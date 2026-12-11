"""Регрессии wiring core/.github/workflows/ab-batch.yml (P1.4).

Workflow запускает живой A/B-батч (dispatch agent/publish, variables в
core/work), поэтому здесь фиксируются предохранители: только
workflow_dispatch, обязательный confirm=run-ab до любых токенов, inputs
только через env, concurrency без cancel-in-progress, артефакт отчёта.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ab-batch.yml"
BAD_INTERPOLATION = re.compile(r"\$\{\{\s*(inputs\.|github\.event\.inputs\.)")


class AbBatchWorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.data = yaml.safe_load(self.text)
        # PyYAML 1.1 превращает ключ `on` в True.
        self.triggers = self.data.get("on", self.data.get(True))
        self.steps = self.data["jobs"]["ab-batch"]["steps"]

    def test_trigger_is_workflow_dispatch_only(self) -> None:
        self.assertEqual(list(self.triggers), ["workflow_dispatch"])
        for forbidden in ("push", "pull_request", "schedule", "workflow_run", "repository_dispatch"):
            self.assertNotIn(forbidden, self.triggers)

    def test_inputs_defaults(self) -> None:
        inputs = self.triggers["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["pairs_file"]["default"], "scripts/ab_batch.yml")
        self.assertEqual(inputs["pairs"]["default"], "")
        self.assertEqual(inputs["model_route"]["default"], "glm-5.3-flash-nvidia")
        self.assertEqual(inputs["target"]["default"], "fain")
        self.assertEqual(str(inputs["max_pairs"]["default"]), "1")
        self.assertIs(inputs["dry_run"]["default"], True)
        self.assertIs(inputs["create_issues"]["default"], False)
        self.assertEqual(inputs["slot_wait_seconds"]["default"], "0")
        self.assertTrue(inputs["confirm"]["required"])

    def test_confirm_gate_fails_fast_before_checkout_and_tokens(self) -> None:
        gate = self.steps[0]
        self.assertEqual(gate.get("name"), "Confirm gate")
        self.assertEqual(gate["env"]["CONFIRM"], "${{ inputs.confirm }}")
        self.assertIn('!= "run-ab"', gate["run"])
        self.assertIn("exit 1", gate["run"])
        # Гейт — первый шаг: до него нет ни checkout, ни выдачи токенов.
        gate_index = self.steps.index(gate)
        for step in self.steps[:gate_index]:
            uses = step.get("uses") or ""
            self.assertNotIn("create-github-app-token", uses)
            self.assertNotIn("checkout", uses)
        self.assertEqual(gate_index, 0)

    def test_no_input_interpolation_in_run_blocks(self) -> None:
        for step in self.steps:
            run = step.get("run")
            if isinstance(run, str):
                self.assertIsNone(BAD_INTERPOLATION.search(run),
                                  f"inputs интерполированы в run шага {step.get('name')!r}")

    def test_concurrency_group_without_cancel(self) -> None:
        concurrency = self.data["concurrency"]
        self.assertEqual(concurrency["group"], "core-ab-batch")
        self.assertIs(concurrency["cancel-in-progress"], False)

    def test_timeout_is_360_minutes(self) -> None:
        self.assertEqual(self.data["jobs"]["ab-batch"]["timeout-minutes"], 360)

    def test_run_step_invokes_ab_batch_with_env(self) -> None:
        step = next(s for s in self.steps if s.get("name") == "Run ab-batch")
        env = step["env"]
        self.assertEqual(env["GH_TOKEN"], "${{ steps.app-token.outputs.token }}")
        self.assertEqual(env["MODEL_ROUTE"], "${{ inputs.model_route }}")
        self.assertEqual(env["TARGET"], "${{ inputs.target }}")
        self.assertEqual(env["MAX_PAIRS"], "${{ inputs.max_pairs }}")
        self.assertEqual(env["DRY_RUN"], "${{ inputs.dry_run }}")
        self.assertEqual(env["CREATE_ISSUES"], "${{ inputs.create_issues }}")
        self.assertEqual(env["SLOT_WAIT_SECONDS"], "${{ inputs.slot_wait_seconds }}")
        run = step["run"]
        self.assertIn("python scripts/ab_batch.py", run)
        self.assertIn("--pairs-file", run)
        self.assertIn("--pairs ", run)
        self.assertIn("--dry-run", run)
        self.assertIn("--no-dry-run", run)
        self.assertIn("--max-pairs", run)
        self.assertIn("--create-issues", run)
        self.assertIn("--slot-wait-seconds", run)
        self.assertIn('CREATE_ISSUES" = "true" ] && [ -n "$PAIRS"', run)
        self.assertIn('SLOT_WAIT_SECONDS" =~ ^[0-9]+$', run)

    def test_single_ab_batch_invocation(self) -> None:
        invocations = sum(
            (s.get("run") or "").count("scripts/ab_batch.py")
            for s in self.steps
        )
        self.assertEqual(invocations, 1)

    def test_restore_not_duplicated_in_workflow(self) -> None:
        # restore переменных делает сам скрипт в finally — workflow не должен
        # дублировать set/delete переменных.
        for step in self.steps:
            run = step.get("run") or ""
            self.assertNotIn("set_variable", run)
            self.assertNotIn("delete_variable", run)

    def test_report_artifact_uploaded(self) -> None:
        step = next(s for s in self.steps if s.get("name") == "Upload report")
        self.assertEqual(step.get("if"), "always()")
        self.assertIn("actions/upload-artifact", step["uses"])
        self.assertIn("ab_batch_report.json", step["with"]["path"])

    def test_step_summary_always_runs_and_reads_report(self) -> None:
        step = next(s for s in self.steps if s.get("name") == "Step summary")
        self.assertEqual(step.get("if"), "always()")
        self.assertIn("ab_batch_report.json", step["run"])
        self.assertIn("GITHUB_STEP_SUMMARY", step["run"])

    def test_app_token_covers_core_work_target(self) -> None:
        step = next(s for s in self.steps if "app-token" in (s.get("id") or ""))
        repos = step["with"]["repositories"]
        self.assertIn("github.event.repository.name", repos)  # core
        self.assertIn("harness-work", repos)
        self.assertIn("steps.target.outputs.name", repos)  # target


if __name__ == "__main__":
    unittest.main()
