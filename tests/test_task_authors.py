from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from scripts.dispatch import (
    ALLOWED_TASK_AUTHORS,
    TRUSTED_BOT_AUTHORS,
    author_allowed,
    trusted_bot,
)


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
        # Template should NOT auto-apply harness:task label (user must add it manually)
        # But it MAY have other labels like allow-deps, allow-assets for sandbox
        self.assertNotIn("harness:task", template)
        # Check it has the expected default labels for the task form
        self.assertIn("allow-deps", template)
        self.assertIn("allow-assets", template)
        # Target больше не выбирается руками в форме (владелец 2026-12-10):
        # его определяет triage лёгкой моделью по тексту задачи. Ручной
        # override — только префикс [alias] в title или лейбл target:<alias>.
        self.assertNotIn("type: dropdown", template)
        self.assertNotIn("id: target", template)
        self.assertIn("triage", template)
        self.assertNotIn("sandbox", template)


class TrustedBotAuthorsTest(unittest.TestCase):
    """Боты харнеса создают задачи сами — их author_association=NONE."""

    def test_known_harness_bots_are_trusted(self) -> None:
        self.assertTrue(trusted_bot("free-autonomy-harness-bot[bot]"))
        self.assertTrue(trusted_bot("free-autonomy-harness-settings[bot]"))
        self.assertTrue(trusted_bot("FREE-AUTONOMY-HARNESS-BOT[BOT]"))

    def test_foreign_bots_are_not_trusted(self) -> None:
        self.assertFalse(trusted_bot("some-other-bot[bot]"))
        self.assertFalse(trusted_bot(""))
        self.assertFalse(trusted_bot("random-user"))

    def test_env_extends_trusted_list(self) -> None:
        with mock.patch.dict("os.environ", {"HARNESS_TRUSTED_BOTS": "my-bot[bot], other-bot"}):
            self.assertTrue(trusted_bot("my-bot[bot]"))
            self.assertTrue(trusted_bot("other-bot"))
            self.assertFalse(trusted_bot("third-bot"))

    def test_author_allowed_accepts_members_and_bots(self) -> None:
        self.assertTrue(author_allowed("MEMBER", "nikita"))
        self.assertTrue(author_allowed("OWNER", "nikita"))
        self.assertTrue(author_allowed("NONE", "free-autonomy-harness-bot[bot]"))
        self.assertFalse(author_allowed("NONE", "random-user"))
        self.assertFalse(author_allowed("", ""))

    def test_trusted_bot_set_contains_harness_apps(self) -> None:
        self.assertIn("free-autonomy-harness-bot[bot]", TRUSTED_BOT_AUTHORS)
        self.assertIn("free-autonomy-harness-settings[bot]", TRUSTED_BOT_AUTHORS)


if __name__ == "__main__":
    unittest.main()
