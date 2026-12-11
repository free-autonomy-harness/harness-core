"""Регрессии read-only `core / ab-compare`."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows" / "ab-compare.yml"


class AbCompareWorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WF.read_text(encoding="utf-8")
        self.doc = yaml.safe_load(self.text)
        self.on = self.doc.get("on", self.doc.get(True))

    def test_only_manual_read_only(self) -> None:
        self.assertEqual(list(self.on), ["workflow_dispatch"])
        self.assertEqual(self.doc["permissions"], {"contents": "read"})
        self.assertNotIn("schedule", self.on)

    def test_downloads_artifacts_and_compares(self) -> None:
        self.assertIn("scripts/ab_download_reports.py", self.text)
        self.assertIn("scripts/ab_compare.py", self.text)
        self.assertIn("ab_compare.json", self.text)
        self.assertIn("ab_compare.md", self.text)
        self.assertIn("ab-comparison", self.text)

    def test_no_inputs_interpolated_into_run(self) -> None:
        for step in self.doc["jobs"]["compare"]["steps"]:
            run = step.get("run") or ""
            self.assertIsNone(re.search(r"\$\{\{\s*inputs\.", run), step.get("name"))

    def test_limits_validated(self) -> None:
        self.assertIn('LIMIT" -lt 1', self.text)
        self.assertIn('LIMIT" -gt 100', self.text)
        self.assertIn('MIN_PAIRS" -lt 1', self.text)

    def test_token_is_core_only_actions_read(self) -> None:
        step = next(s for s in self.doc["jobs"]["compare"]["steps"] if s.get("id") == "app-token")
        self.assertEqual(step["with"]["permission-actions"], "read")
        self.assertEqual(step["with"]["repositories"], "${{ github.event.repository.name }}")


if __name__ == "__main__":
    unittest.main()
