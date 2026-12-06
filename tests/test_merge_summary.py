"""P2.6: человеческий итог закрытия по PR — «Сделано / Проверено / Осталось».

Живой разбор core#17 показал: при merge в issue оставалась только техническая
шапка (PR/route/files/verify), а «что сделано и что осталось» понять было
нельзя. Блок вспомогательный — его сбой не должен мешать закрытию issue.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import publish.run as publish_run  # noqa: E402

ISSUE_BODY = """Задача: собрать приложение.

## Done when

- [ ] `npm run build` проходит
- [ ] unit-тесты проходят
"""

def _final_comment(core: mock.Mock) -> str:
    """record_success также пишет progress/state — ищем именно итоговый блок."""
    for call in core.comment.call_args_list:
        body = str(call.args[2])
        if "## Harness: готово" in body:
            return body
    raise AssertionError("финальный комментарий не найден")


VERIFY_REPORT = {
    "checks": [
        {"name": "build", "ok": True, "command": "npm run build"},
        {"name": "unit", "ok": True, "command": "npm test"},
    ]
}


class MergeSummaryBlockTest(unittest.TestCase):
    def _block(self, **overrides):
        kwargs = {
            "issue_title": "Собрать приложение",
            "issue_body": ISSUE_BODY,
            "pr": {"number": 5, "html_url": "https://example.invalid/pr/5"},
            "route": "minimax",
            "files": ["app.py", "README.md"],
            "verify_report": VERIFY_REPORT,
            "external_enabled": True,
            "deploy": {
                "state": "done",
                "detail": "deployment и live browser verify прошли",
                "url": "https://run/2",
            },
            "merge_sha": "abcdef1234567890",
        }
        kwargs.update(overrides)
        return publish_run.merge_summary_block(**kwargs)

    def test_has_three_human_sections_and_facts(self) -> None:
        block = self._block()
        self.assertIn("### Сделано", block)
        self.assertIn("### Проверено", block)
        self.assertIn("### Осталось", block)
        self.assertIn("Собрать приложение", block)
        self.assertIn("https://example.invalid/pr/5", block)
        self.assertIn("`abcdef123456`", block)  # короткий merge sha
        self.assertIn("app.py, README.md", block)
        self.assertIn("build=ok, unit=ok", block)
        self.assertIn("пройдена", block)
        self.assertIn("deployment и live browser verify прошли", block)
        self.assertIn("https://run/2", block)

    def test_uncovered_done_when_items_are_listed(self) -> None:
        block = self._block(
            issue_body="## Done when\n\n- [ ] сделать что-то без автопроверки\n",
        )
        self.assertIn("- [ ] сделать что-то без автопроверки", block)

    def test_all_covered_means_nothing_left(self) -> None:
        block = self._block()
        tail = block.split("### Осталось", 1)[1].strip()
        self.assertEqual(tail, "- —")

    def test_missing_deploy_and_disabled_external_are_honest(self) -> None:
        # run_deployment_gate в тестах может быть Mock — не словарь.
        block = self._block(deploy=mock.Mock(), external_enabled=False)
        self.assertIn("Deploy: не выполнялся", block)
        self.assertIn("выключена (manifest)", block)

    def test_missing_title_and_sha_do_not_crash(self) -> None:
        block = self._block(issue_title="", merge_sha="")
        self.assertIn("Задача: —", block)
        self.assertNotIn("```", block)


class RecordSuccessTest(unittest.TestCase):
    def test_posts_human_block_and_redacts_tokens(self) -> None:
        core = mock.Mock()
        core.issue_comments.return_value = []
        token = "ghp_" + "a" * 36
        publish_run.record_success(
            core,
            "o/core",
            9,
            pr={"number": 5, "html_url": "https://example.invalid/pr/5"},
            route="test",
            files=["app.py"],
            verify_report=VERIFY_REPORT,
            issue_title=f"Починить {token}",
            issue_body=ISSUE_BODY,
            merge_sha="abcdef1234567890",
        )
        core.add_labels.assert_any_call("o/core", 9, ["harness:done"])
        core.close_issue.assert_called_once_with("o/core", 9)
        posted = _final_comment(core)
        self.assertIn("## Harness: готово", posted)
        self.assertIn("### Сделано", posted)
        self.assertNotIn(token, posted)
        self.assertIn("***", posted)

    def test_summary_failure_does_not_block_closing(self) -> None:
        core = mock.Mock()
        core.issue_comments.return_value = []
        with mock.patch.object(
            publish_run,
            "merge_summary_block",
            side_effect=RuntimeError("boom"),
        ):
            publish_run.record_success(
                core,
                "o/core",
                9,
                pr={"number": 5, "html_url": "https://example.invalid/pr/5"},
                route="test",
                files=["app.py"],
                verify_report=VERIFY_REPORT,
            )
        core.close_issue.assert_called_once_with("o/core", 9)
        posted = _final_comment(core)
        self.assertIn("## Harness: готово", posted)
        # Технический fallback сохраняет прежнюю информацию.
        self.assertIn("https://example.invalid/pr/5", posted)


if __name__ == "__main__":
    unittest.main()
