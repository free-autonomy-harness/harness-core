from __future__ import annotations

import unittest
from pathlib import Path

from scripts.dispatch import ALLOWED_TASK_AUTHORS


ROOT = Path(__file__).resolve().parents[1]


class TaskAuthorsTest(unittest.TestCase):
    def test_only_trusted_authors_can_dispatch(self) -> None:
        self.assertIn("OWNER", ALLOWED_TASK_AUTHORS)
        self.assertIn("MEMBER", ALLOWED_TASK_AUTHORS)
        self.assertIn("COLLABORATOR", ALLOWED_TASK_AUTHORS)
        self.assertIn("CONTRIBUTOR", ALLOWED_TASK_AUTHORS)
        for association in ("NONE", "FIRST_TIMER", "FIRST_TIME_CONTRIBUTOR", "MANNEQUIN"):
            self.assertNotIn(association, ALLOWED_TASK_AUTHORS)

    def test_issue_template_does_not_auto_apply_task_label(self) -> None:
        template = (ROOT / ".github" / "ISSUE_TEMPLATE" / "harness-task.yml").read_text(encoding="utf-8")
        self.assertIn("labels: []", template)


if __name__ == "__main__":
    unittest.main()
