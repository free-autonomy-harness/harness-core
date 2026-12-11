"""Workflow `core / harness2-lab`: безопасный offline benchmark без секретов в run."""
from __future__ import annotations

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows" / "harness2-lab.yml"
SCRIPT = ROOT / "scripts" / "harness2_lab.sh"


class Harness2LabWorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WF.read_text(encoding="utf-8")
        self.doc = yaml.safe_load(self.text)
        self.on = self.doc.get("on", self.doc.get(True))

    def test_only_manual_dispatch(self) -> None:
        self.assertIn("workflow_dispatch", self.on)
        self.assertNotIn("schedule", self.on)
        self.assertNotIn("pull_request", self.on)
        self.assertNotIn("push", self.on)

    def test_run_requires_confirm(self) -> None:
        self.assertIn("inputs.mode == 'run' && inputs.confirm != 'run-harness2'", self.text)
        self.assertIn("run-harness2", self.text)

    def test_inputs_not_interpolated_into_run_script(self) -> None:
        # Вызов скрипта только через $MODE, не через inputs напрямую (CV103).
        self.assertIn('bash scripts/harness2_lab.sh "$MODE"', self.text)
        self.assertNotIn('bash scripts/harness2_lab.sh "${{ inputs.mode }}"', self.text)

    def test_nvidia_secrets_only_env(self) -> None:
        self.assertIn("NVIDIA_API_KEY: ${{ secrets.NVIDIA_API_KEY }}", self.text)
        self.assertNotIn("HARNESS2_JUDGE_API_KEY: ${{ secrets", self.text)
        self.assertIn("HARNESS2_JUDGE_BASE_URL: https://integrate.api.nvidia.com/v1", self.text)

    def test_cache_and_artifacts(self) -> None:
        self.assertIn("actions/cache@v4", self.text)
        self.assertIn("actions/upload-artifact@v4", self.text)
        self.assertIn(".harness-state/harness2-lab", self.text)

    def test_script_modes_and_commit_pinned(self) -> None:
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("6868817518876de8fd170c6a8354daca273b6191", script)
        for mode in ("setup", "check", "run"):
            self.assertIn(mode, script)
        self.assertIn("NVIDIA_API_KEY is required for run", script)


if __name__ == "__main__":
    unittest.main()
