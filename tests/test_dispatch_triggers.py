"""Триггеры `core / dispatch`: закрытие активной задачи будит очередь.

Живой факт 2026-12-07: sandbox#24 закрылся в 14:51 (событие issues/closed
с лейблом done — job был skipped), а fain#25 ждал бы cron, который GitHub
реально откладывает на часы (последние schedule-запуски: 00:32, 08:59 при
cron */15). Слот должен освобождаться немедленно.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "dispatch.yml"


class DispatchTriggersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = yaml.safe_load(WF.read_text(encoding="utf-8"))
        self.on = self.doc.get("on", self.doc.get(True, {}))
        self.job_if = str(self.doc["jobs"]["dispatch"]["if"])

    def test_issues_closed_is_a_trigger(self) -> None:
        issues = self.on["issues"]
        self.assertIn("closed", issues["types"])
        self.assertIn("labeled", issues["types"])

    def test_job_runs_on_closed_action(self) -> None:
        self.assertIn("github.event.action == 'closed'", self.job_if)

    def test_schedule_kept_as_fallback(self) -> None:
        # Даже ненадёжный cron остаётся страховкой на случай потери событий.
        self.assertTrue(self.on.get("schedule"))


if __name__ == "__main__":
    unittest.main()
