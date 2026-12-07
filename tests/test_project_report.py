"""Тесты P2.9: проектный отчёт (PR → задача → merge sha → вердикт тест-юзера).

Живой повод (владелец, 2026-12-07): «коммиты в sandbox/lab есть, но issues
закрыты и непонятно, что произошло» — разрозненные артефакты не складывались
в одну картинку для человека.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from scripts.project_report import (
    collect_merged_prs,
    collect_project_activity,
    collect_recent_commits,
    collect_last_verdict,
    load_projects,
    render_report,
)


class FakeGitHub:
    def __init__(
        self,
        pulls: list[dict[str, Any]] | None = None,
        commits: list[dict[str, Any]] | None = None,
        issues: list[dict[str, Any]] | None = None,
        founding_comments: list[dict[str, Any]] | None = None,
    ) -> None:
        self.pulls = pulls or []
        self.commits = commits or []
        self.issues = issues or []
        self.founding_comments = founding_comments or []

    def list_pulls(self, repo: str, state: str = "closed", per_page: int = 100):
        return self.pulls

    def list_commits(self, repo: str, sha: str = "main", per_page: int = 30):
        return self.commits

    def list_target_issues(self, repo: str, alias: str, per_page: int = 100):
        return [
            i for i in self.issues
            if isinstance(i, dict) and not i.get("pull_request")
        ]

    def issue_comments(self, repo: str, number: int, per_page: int = 100):
        return self.founding_comments


def pr(number: int, title: str, merged_at: str, sha: str, ref: str) -> dict[str, Any]:
    return {
        "number": number,
        "title": title,
        "merged_at": merged_at,
        "merge_commit_sha": sha,
        "html_url": f"https://github.com/o/sandbox/pull/{number}",
        "head": {"ref": ref},
        "merged_at_full": None,
    }


class CollectMergedPrsTest(unittest.TestCase):
    def test_only_merged_prs_newest_first(self) -> None:
        gh = FakeGitHub(pulls=[
            pr(3, "open one", "", "s3", "harness/spec-3"),           # не слит
            pr(2, "merged second", "2026-12-06T10:00:00Z", "s2", "feature/x"),
            pr(1, "merged first", "2026-12-05T09:00:00Z", "s1", "harness/spec-13"),
        ])
        out = collect_merged_prs(gh, "o/sandbox")
        self.assertEqual([p["number"] for p in out], [2, 1])
        self.assertEqual(out[1]["issue"], 13)
        self.assertEqual(out[0]["issue"], 0)

    def test_limit(self) -> None:
        gh = FakeGitHub(pulls=[pr(i, "t", "2026-12-01T00:00:00Z", f"s{i}", "x") for i in range(20)])
        self.assertEqual(len(collect_merged_prs(gh, "o/sandbox", limit=5)), 5)


class RecentCommitsTest(unittest.TestCase):
    def test_commits_shape(self) -> None:
        gh = FakeGitHub(commits=[{
            "sha": "abcdef1234567890",
            "commit": {"message": "fix: base path\n\ndetail",
                       "author": {"date": "2026-12-06T12:00:00Z"}},
            "author": {"login": "free-autonomy-harness-bot[bot]"},
        }])
        out = collect_recent_commits(gh, "o/sandbox")
        self.assertEqual(out[0]["sha"], "abcdef1")
        self.assertEqual(out[0]["message"], "fix: base path")
        self.assertEqual(out[0]["author"], "free-autonomy-harness-bot[bot]")


class LastVerdictTest(unittest.TestCase):
    def test_last_verdict_ok(self) -> None:
        gh = FakeGitHub(founding_comments=[
            {"created_at": "2026-12-03T19:48:02Z", "html_url": "u1",
             "body": "## ⚠️ Тестовый пользователь: у изначального ишью остались пробелы\n- что-то"},
            {"created_at": "2026-12-05T06:51:29Z", "html_url": "u2",
             "body": "## ✅ Тестовый пользователь: результат соответствует изначальному ишью\n"
                     "- Соответствие изначальному ишью: **да**"},
        ])
        verdict = collect_last_verdict(gh, "o/core", 13)
        self.assertTrue(verdict["ok"])
        self.assertEqual(verdict["at"], "2026-12-05T06:51:29Z")
        self.assertIn("✅", verdict["excerpt"])

    def test_no_founding_issue(self) -> None:
        self.assertIsNone(collect_last_verdict(FakeGitHub(), "o/core", 0))


class CollectProjectActivityTest(unittest.TestCase):
    def test_issue_titles_attached_to_prs(self) -> None:
        gh = FakeGitHub(
            pulls=[pr(1, "PR title", "2026-12-06T10:00:00Z", "abc1234567", "harness/spec-13")],
            issues=[
                {"number": 13, "title": "[sandbox] Fix whitescreen", "state": "closed",
                 "html_url": "u13", "closed_at": "2026-12-05T12:00:00Z"},
                {"number": 18, "title": "[ab] open task", "state": "open",
                 "html_url": "u18"},
                # PR-объекты не должны попасть в задачи:
                {"number": 99, "title": "pull request", "state": "closed",
                 "html_url": "u99", "pull_request": {"url": "x"}},
            ],
            founding_comments=[{
                "created_at": "2026-12-05T06:51:29Z", "html_url": "u2",
                "body": "## ✅ Тестовый пользователь: результат соответствует изначальному ишью",
            }],
        )
        activity = collect_project_activity(
            gh, "o/core",
            {"alias": "sandbox", "repo": "o/sandbox", "founding_issue": 13,
             "url": "https://live"},
        )
        self.assertEqual(activity["prs"][0]["issue_title"], "[sandbox] Fix whitescreen")
        self.assertEqual([i["number"] for i in activity["closed_issues"]], [13])
        self.assertEqual([i["number"] for i in activity["open_issues"]], [18])
        self.assertTrue(activity["verdict"]["ok"])

    def test_render_report_contains_all_sections(self) -> None:
        gh = FakeGitHub(
            pulls=[pr(1, "PR title", "2026-12-06T10:00:00Z", "abc1234567", "harness/spec-13")],
            issues=[{"number": 13, "title": "task", "state": "closed",
                     "html_url": "u13", "closed_at": "2026-12-05T12:00:00Z"}],
            founding_comments=[{
                "created_at": "2026-12-05T06:51:29Z", "html_url": "u2",
                "body": "## ✅ Тестовый пользователь: результат соответствует",
            }],
        )
        report = [
            collect_project_activity(gh, "o/core", {
                "alias": "sandbox", "repo": "o/sandbox", "founding_issue": 13,
                "url": "https://live.example",
            })
        ]
        text = render_report(report, date_iso="2026-12-07T08:00:00Z")
        # Человекочитаемая суть одной строкой:
        self.assertIn("### sandbox — https://live.example", text)
        self.assertIn("**Итог:** всего слито PR: 1", text)
        self.assertIn("тест-юзер подтвердил результат ✅", text)
        self.assertIn("в работе задач нет", text)
        self.assertIn("[#1](https://github.com/o/sandbox/pull/1)", text)
        self.assertIn("#13 task", text)
        self.assertIn("`abc1234567`", text)
        self.assertIn("Закрытые задачи (1): #13 task", text)

    def test_counts_never_exceed_shown_lists(self) -> None:
        """Счётчики согласованы со списком: «и ещё N» вместо тихой обрезки.

        Живой повод (владелец): «создано 6 закрыто 9, в списке 5 — что?».
        """
        gh = FakeGitHub(
            issues=[
                {"number": i, "title": f"task {i}", "state": "closed",
                 "html_url": f"u{i}", "closed_at": "2026-12-05T12:00:00Z"}
                for i in range(1, 10)
            ],
        )
        activity = collect_project_activity(gh, "o/core", {
            "alias": "sandbox", "repo": "o/sandbox", "founding_issue": 0, "url": "",
        }, issues_limit=30)
        text = render_report([activity], date_iso="2026-12-07T08:00:00Z")
        self.assertIn("Закрытые задачи (9):", text)
        self.assertIn("…и ещё 4", text)


class LoadProjectsTest(unittest.TestCase):
    def test_loads_manifests(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sandbox.yml").write_text(
                "alias: sandbox\nrepo: o/sandbox\nfounding_issue: 13\n"
                "deployment:\n  url: https://live\n",
                encoding="utf-8",
            )
            (root / "broken.yml").write_text("[]\n", encoding="utf-8")
            projects = load_projects(root)
            self.assertEqual(len(projects), 1)
            self.assertEqual(projects[0]["alias"], "sandbox")
            self.assertEqual(projects[0]["founding_issue"], 13)
            self.assertEqual(projects[0]["url"], "https://live")


if __name__ == "__main__":
    unittest.main()
