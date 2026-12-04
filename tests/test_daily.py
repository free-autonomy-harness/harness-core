from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import daily  # noqa: E402
from scripts.daily import RUNS_LIMIT, collect_digest, render_digest  # noqa: E402


def make_issue(number: int, title: str, label_names: list[str], *, state: str = "open") -> dict:
    """Fixture-issue в форме, близкой к ответу GitHub API."""
    return {
        "number": number,
        "title": title,
        "state": state,
        "labels": [{"name": name} for name in label_names],
    }


class MockGitHub:
    """Фейковый GitHub с AND-семантикой меток, как у реального API.

    По сети ничего не ходит: list_issues фильтрует fixture-ишью,
    list_workflow_runs отдаёт fixture-прогоны, comment только запоминает.
    """

    def __init__(
        self,
        issues: list[dict],
        runs: list[dict] | None = None,
        comments: list[dict] | None = None,
        runs_by_repo: dict[str, list[dict]] | None = None,
    ) -> None:
        self.issues = issues
        self.runs = runs or []
        self.runs_by_repo = runs_by_repo or {}
        self.comments = comments or []
        self.posted: list[tuple[str, int, str]] = []

    def list_issues(self, repo, labels=None, state="open"):
        wanted = set(labels or ())
        return [
            issue
            for issue in self.issues
            if issue.get("state") == state
            and wanted <= {label["name"] for label in issue.get("labels", [])}
        ]

    def list_workflow_runs(self, repo, per_page=30):
        runs = self.runs_by_repo.get(repo, self.runs)
        return {"total_count": len(runs), "workflow_runs": runs[:per_page]}

    def issue_comments(self, repo, number, per_page=100):
        return list(self.comments)

    def comment(self, repo, number, body):
        self.posted.append((repo, number, body))
        return {"id": 1, "html_url": f"https://github.com/{repo}/issues/{number}"}


DIARY_COMMENT = {
    "created_at": "2026-12-04T07:00:00Z",
    "html_url": "https://github.com/o/core/issues/15#issuecomment-1",
    "body": (
        "<!-- test-user:verdict -->\n"
        "\n"
        "- Проект: sandbox\n"
        "- Вердикт: done ✅\n"
        "- Дата: 2026-12-04\n"
        "- Расхождений: 0\n"
        "- Новых задач: 0\n"
        "- Живой URL: https://example.test/\n"
        "- Ишью: https://github.com/o/core/issues/13\n"
    ),
}


FIXTURE_ISSUES = [
    make_issue(1, "Починить guard", ["harness:backlog", "target:sandbox"]),
    make_issue(2, "Добавить тесты дайджеста", ["harness:backlog"]),
    # Issue с обеими активными метками: в дайджесте должен быть ровно один раз.
    make_issue(3, "Задача с двумя метками", ["harness:task", "harness:continue"]),
    make_issue(4, "Продолжить итерацию", ["harness:continue"]),
    make_issue(5, "Упавший прогон", ["harness:failed"]),
    make_issue(6, "Посторонний вопрос", ["question"]),
    make_issue(7, "Закрытая задача из очереди", ["harness:backlog"], state="closed"),
]

FIXTURE_RUNS = [
    {"id": 1001, "name": "daily", "status": "completed", "conclusion": "success",
     "created_at": "2026-12-03T09:00:00Z"},
    {"id": 1002, "name": "work", "status": "in_progress", "conclusion": None,
     "created_at": "2026-12-03T09:05:00Z"},
]


def all_titles(digest: dict) -> list[str]:
    return digest["backlog"]["titles"] + digest["active"] + digest["failed"]


class CollectDigestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gh = MockGitHub(list(FIXTURE_ISSUES), list(FIXTURE_RUNS))
        self.digest = collect_digest(self.gh, "o/core", "o/sandbox")

    def test_backlog_count_and_titles(self) -> None:
        self.assertEqual(self.digest["backlog"]["count"], 2)
        self.assertEqual(
            self.digest["backlog"]["titles"],
            ["Починить guard", "Добавить тесты дайджеста"],
        )

    def test_active_groups_task_and_continue_without_duplicates(self) -> None:
        # issue #3 носит обе метки и попадает в список ровно один раз.
        self.assertEqual(
            self.digest["active"],
            ["Задача с двумя метками", "Продолжить итерацию"],
        )

    def test_failed_titles(self) -> None:
        self.assertEqual(self.digest["failed"], ["Упавший прогон"])

    def test_issue_without_needed_labels_excluded(self) -> None:
        self.assertNotIn("Посторонний вопрос", all_titles(self.digest))

    def test_closed_issue_excluded(self) -> None:
        self.assertNotIn("Закрытая задача из очереди", all_titles(self.digest))

    def test_runs_shape(self) -> None:
        self.assertEqual(len(self.digest["runs"]), 2)
        self.assertEqual(
            set(self.digest["runs"][0]),
            {"id", "name", "status", "conclusion", "created_at", "project"},
        )
        # Свежие сверху: 1002 (09:05) раньше 1001 (09:00).
        self.assertEqual(self.digest["runs"][0]["name"], "work")
        self.assertIsNone(self.digest["runs"][0]["conclusion"])
        # Обратная совместимость: без run_sources проект — короткое имя репо.
        self.assertEqual(self.digest["runs"][0]["project"], "sandbox")

    def test_backlog_titles_capped_but_count_total(self) -> None:
        issues = [
            make_issue(100 + i, f"Задача {i}", ["harness:backlog"]) for i in range(12)
        ]
        digest = collect_digest(MockGitHub(issues), "o/core", "o/sandbox")
        self.assertEqual(digest["backlog"]["count"], 12)
        self.assertEqual(len(digest["backlog"]["titles"]), 10)

    def test_runs_capped_at_ten(self) -> None:
        runs = [
            {"id": i, "name": "daily", "status": "completed", "conclusion": "success",
             "created_at": "2026-12-03T00:00:00Z"}
            for i in range(RUNS_LIMIT + 2)
        ]
        digest = collect_digest(MockGitHub([], runs), "o/core", "o/sandbox")
        self.assertEqual(len(digest["runs"]), RUNS_LIMIT)

    def test_runs_merge_all_projects_newest_first(self) -> None:
        """Живой баг мульти-target: прогоны со всех проектов, а не projects[0]."""
        gh = MockGitHub(
            [],
            runs_by_repo={
                "o/harness-lab": [
                    {"id": 2001, "name": "Deploy", "status": "completed",
                     "conclusion": "success", "created_at": "2026-12-04T18:00:00Z"},
                ],
                "o/harness-sandbox": [
                    {"id": 1002, "name": "Deploy", "status": "completed",
                     "conclusion": "success", "created_at": "2026-12-03T21:06:46Z"},
                    {"id": 1001, "name": "pages", "status": "completed",
                     "conclusion": "failure", "created_at": "2026-12-02T20:58:25Z"},
                ],
            },
        )
        digest = collect_digest(
            gh, "o/core", "o/harness-lab",
            run_sources=[
                {"alias": "lab", "repo": "o/harness-lab"},
                {"alias": "sandbox", "repo": "o/harness-sandbox"},
            ],
        )
        self.assertEqual([run["id"] for run in digest["runs"]], [2001, 1002, 1001])
        self.assertEqual(
            [run["project"] for run in digest["runs"]], ["lab", "sandbox", "sandbox"]
        )
        # Дедуп по id: один и тот же id в двух источниках не задваивается.
        gh_dup = MockGitHub(
            [],
            runs_by_repo={
                "o/harness-lab": [dict(FIXTURE_RUNS[0])],
                "o/harness-sandbox": [dict(FIXTURE_RUNS[0])],
            },
        )
        digest_dup = collect_digest(
            gh_dup, "o/core", "o/harness-lab",
            run_sources=[
                {"alias": "lab", "repo": "o/harness-lab"},
                {"alias": "sandbox", "repo": "o/harness-sandbox"},
            ],
        )
        self.assertEqual(len(digest_dup["runs"]), 1)


class RenderDigestTest(unittest.TestCase):
    def test_renders_header_sections_and_date(self) -> None:
        digest = collect_digest(
            MockGitHub(list(FIXTURE_ISSUES), list(FIXTURE_RUNS)), "o/core", "o/sandbox"
        )
        text = render_digest(digest, date_iso="2026-12-03")
        self.assertTrue(text.startswith("# Дневной дайджест 2026-12-03"))
        for section in ("## Очередь", "## Активные", "## Провалы", "## Последние прогоны"):
            self.assertIn(section, text)
        self.assertIn("Починить guard", text)
        # Issue с двумя метками не дублируется и в отрисовке.
        self.assertEqual(text.count("Задача с двумя метками"), 1)
        self.assertIn(
            "| sandbox | 1001 | daily | completed | success | 2026-12-03T09:00:00Z |",
            text,
        )
        # conclusion=None у идущего прогона не роняет таблицу.
        self.assertIn(
            "| sandbox | 1002 | work | in_progress | — | 2026-12-03T09:05:00Z |", text
        )

    def test_empty_digest_sections_show_dash(self) -> None:
        text = render_digest(
            {"backlog": {"count": 0, "titles": []}, "active": [], "failed": [], "runs": []},
            date_iso="2026-12-03",
        )
        self.assertTrue(text.startswith("# Дневной дайджест 2026-12-03"))
        # 5 секций: очередь, активные, провалы, прогоны, тестирующий юзер
        self.assertEqual(text.count("—"), 5)

    def test_backlog_count_rendered(self) -> None:
        digest = collect_digest(
            MockGitHub([make_issue(9, "Одна в очереди", ["harness:backlog"])]),
            "o/core",
            "o/sandbox",
        )
        text = render_digest(digest, date_iso="2026-12-03")
        self.assertIn("Всего в очереди: 1", text)
        self.assertIn("- Одна в очереди", text)


class TestUserVerdictsTest(unittest.TestCase):
    """A3: интеграция test-user в дневник — сводки видны в дайджесте."""

    def test_parses_fields_from_marker_comment(self) -> None:
        fields = daily.parse_test_user_fields(DIARY_COMMENT["body"])
        self.assertEqual(fields["project"], "sandbox")
        self.assertEqual(fields["verdict"], "done ✅")
        self.assertEqual(fields["date"], "2026-12-04")
        self.assertEqual(fields["mismatches"], "0")
        self.assertEqual(fields["tasks"], "0")

    def test_unknown_labels_are_ignored(self) -> None:
        fields = daily.parse_test_user_fields(
            "<!-- test-user:verdict -->\n- Чужое поле: x\n- Проект: demo\n"
        )
        self.assertEqual(fields, {"project": "demo"})

    def test_collect_reads_verdicts_from_diary(self) -> None:
        gh = MockGitHub([], comments=[DIARY_COMMENT])
        verdicts = daily.collect_test_user_verdicts(gh, "o/core", 15)
        self.assertEqual(len(verdicts), 1)
        self.assertEqual(verdicts[0]["project"], "sandbox")
        self.assertEqual(verdicts[0]["verdict"], "done ✅")

    def test_collect_without_diary_issue_returns_empty(self) -> None:
        gh = MockGitHub([], comments=[DIARY_COMMENT])
        self.assertEqual(daily.collect_test_user_verdicts(gh, "o/core", None), [])
        self.assertEqual(daily.collect_test_user_verdicts(gh, "o/core", 0), [])

    def test_collect_ignores_comments_without_marker(self) -> None:
        gh = MockGitHub([], comments=[{"body": "обычный комментарий", "created_at": "x"}])
        self.assertEqual(daily.collect_test_user_verdicts(gh, "o/core", 15), [])

    def test_digest_contains_test_user_section(self) -> None:
        gh = MockGitHub(list(FIXTURE_ISSUES), list(FIXTURE_RUNS), comments=[DIARY_COMMENT])
        digest = collect_digest(gh, "o/core", "o/sandbox", diary_issue=15)
        text = render_digest(digest, date_iso="2026-12-04")
        self.assertIn("## Тестирующий юзер", text)
        self.assertIn("| sandbox | done ✅ | 0 | 0 | 2026-12-04 |", text)

    def test_digest_without_verdicts_shows_dash(self) -> None:
        gh = MockGitHub(list(FIXTURE_ISSUES), list(FIXTURE_RUNS))
        digest = collect_digest(gh, "o/core", "o/sandbox", diary_issue=15)
        text = render_digest(digest, date_iso="2026-12-04")
        self.assertIn("## Тестирующий юзер", text)
        self.assertIn("\n—\n", text)


class CliTest(unittest.TestCase):
    def test_cli_prints_writes_file_and_comments_issue(self) -> None:
        gh = MockGitHub(list(FIXTURE_ISSUES), list(FIXTURE_RUNS))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "digest.md"
            buf = io.StringIO()
            with mock.patch.object(daily, "GitHub", return_value=gh), \
                    contextlib.redirect_stdout(buf):
                code = daily.main([
                    "--issue-repo", "o/core",
                    "--target-repo", "o/sandbox",
                    "--comment-issue", "42",
                    "--out", str(out),
                ])
            self.assertEqual(code, 0)
            text = out.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# Дневной дайджест "))
            self.assertIn("## Очередь", text)
            self.assertEqual(buf.getvalue(), text)  # напечатано ровно то же
            self.assertEqual(len(gh.posted), 1)
            repo, number, body = gh.posted[0]
            self.assertEqual((repo, number), ("o/core", 42))
            self.assertEqual(body, text)

    def test_cli_without_optional_flags_does_not_write_or_comment(self) -> None:
        gh = MockGitHub(list(FIXTURE_ISSUES), list(FIXTURE_RUNS))
        buf = io.StringIO()
        with mock.patch.object(daily, "GitHub", return_value=gh), \
                contextlib.redirect_stdout(buf):
            code = daily.main(["--issue-repo", "o/core", "--target-repo", "o/sandbox"])
        self.assertEqual(code, 0)
        self.assertIn("# Дневной дайджест ", buf.getvalue())
        self.assertEqual(gh.posted, [])


if __name__ == "__main__":
    unittest.main()
