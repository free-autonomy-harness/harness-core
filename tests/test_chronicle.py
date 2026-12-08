"""P4.1 «Хроника»: дневные файлы по месяцам, сайт, sync через ветку+PR.

Тесты без сети: фейковый gh-клиент (как в существующих тестах core) отдаёт
фикстуры и запоминает вызовы GitHub API.

Покрыто:
- идемпотентность дня (повторный запуск обновляет файл, а не дублирует);
- структура дерева по месяцам (``YYYY-MM/YYYY-MM-DD.md``);
- redact секретов в контенте (env-значения и высоконадёжные паттерны);
- рендер сайта (index.html, навигация, поиск, без внешних зависимостей);
- CLI-контракты (day/site/sync, коды возврата, dry-run);
- sync: blob→tree→commit→ref→PR, без merge, и отказ публиковать секреты.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import chronicle  # noqa: E402
from scripts.common import GitHubError, HarnessError  # noqa: E402


DAY = "2026-12-07"
OTHER_DAY = "2026-11-30"


def make_issue(number: int, title: str, labels: list[str], *, closed_at: str = "") -> dict[str, Any]:
    return {
        "number": number,
        "title": title,
        "state": "closed",
        "labels": [{"name": name} for name in labels],
        "html_url": f"https://github.com/o/core/issues/{number}",
        "closed_at": closed_at,
    }


MERGE_BODY = """## Harness: готово

### Сделано

- Задача: Починить favicon
- PR: https://github.com/o/sandbox/pull/23 (`cd0725a0556`)
- Маршрут: `minimax`
- Файлы: index.html

### Проверено

- Verify: build=ok
- Внешняя проверка: пройдена

### Осталось

- —

<!-- harness-progress v1 -->
"""

FAILURE_BODY = """## Harness: ошибка

```
RuntimeError: agent timeout
```

details
"""

VERDICT_BODY = """<!-- test-user:verdict -->

- Проект: sandbox
- Вердикт: done ✅
- Дата: 2026-12-07
- Расхождений: 0
- Новых задач: 0
- Живой URL: https://example.test/
- Ишью: https://github.com/o/core/issues/13
"""


class FakeGitHub:
    """Фейковый GitHub: REST-выдача по фикстурам, вызовы записываются."""

    def __init__(
        self,
        issues: list[dict[str, Any]] | None = None,
        comments: dict[int, list[dict[str, Any]]] | None = None,
        runs: list[dict[str, Any]] | None = None,
        runs_by_repo: dict[str, list[dict[str, Any]]] | None = None,
        pulls: list[dict[str, Any]] | None = None,
        tree: list[dict[str, Any]] | None = None,
    ) -> None:
        self.issues = issues or []
        self.comments = comments or {}
        self.runs = runs or []
        self.runs_by_repo = runs_by_repo or {}
        self.pulls = pulls or []
        self.tree = tree or []
        self.posts: list[tuple[str, Any]] = []
        self.patches: list[tuple[str, Any]] = []
        self.created_pulls: list[dict[str, Any]] = []
        self.updated_pulls: list[tuple[int, dict[str, Any]]] = []

    # ------------------------------------------------------------------ read
    def get(self, path: str, **kwargs: Any) -> Any:
        if "/issues?" in path:
            wanted = ""
            for part in path.split("?", 1)[1].split("&"):
                if part.startswith("labels="):
                    wanted = part.split("=", 1)[1].replace("%3A", ":")
            return [
                issue for issue in self.issues
                if not wanted or wanted in {label["name"] for label in issue.get("labels", [])}
            ]
        if "/actions/runs" in path:
            for repo, repo_runs in self.runs_by_repo.items():
                if f"/repos/{repo}/actions/runs" in path:
                    return {"total_count": len(repo_runs), "workflow_runs": repo_runs}
            return {"total_count": len(self.runs), "workflow_runs": self.runs}
        if "/git/trees/" in path:
            return {"tree": self.tree, "truncated": False}
        if "/git/commits/" in path:
            return {"sha": "commit-sha", "tree": {"sha": "tree-sha"}}
        if path.endswith("/repos/o/core") or path.endswith("/repos/o/chronicle"):
            return {"default_branch": "main"}
        return {}

    def issue_comments(self, repo: str, number: int, **kwargs: Any) -> list[dict[str, Any]]:
        return list(self.comments.get(int(number), []))

    def default_branch(self, repo: str) -> str:
        return "main"

    def branch_sha(self, repo: str, branch: str) -> str:
        return "base-sha"

    def list_pulls(self, repo: str, **kwargs: Any) -> list[dict[str, Any]]:
        return list(self.pulls)

    # ----------------------------------------------------------------- write
    def post(self, path: str, data: Any = None, **kwargs: Any) -> Any:
        self.posts.append((path, data))
        if path.endswith("/git/blobs"):
            return {"sha": "blob-sha"}
        if path.endswith("/git/trees"):
            return {"sha": "new-tree-sha"}
        if path.endswith("/git/commits"):
            return {"sha": "new-commit-sha"}
        if path.endswith("/git/refs"):
            return {"ref": (data or {}).get("ref"), "object": {"sha": "new-commit-sha"}}
        return {}

    def patch(self, path: str, data: Any = None, **kwargs: Any) -> Any:
        self.patches.append((path, data))
        return {}

    def create_pull(self, repo: str, title: str, head: str, base: str, body: str) -> dict[str, Any]:
        pull = {
            "number": 7,
            "title": title,
            "head": head,
            "base": base,
            "body": body,
            "html_url": f"https://github.com/{repo}/pull/7",
        }
        self.created_pulls.append(pull)
        return pull

    def update_pull(self, repo: str, number: int, **fields: Any) -> dict[str, Any]:
        self.updated_pulls.append((int(number), fields))
        return {"number": int(number), **fields}


def facts_for_day(gh: FakeGitHub, day: str = DAY) -> dict[str, Any]:
    return chronicle.collect_day_facts(
        gh, issue_repo="o/core", diary_issue=15, day=day
    )


class ParseMergeSummaryTest(unittest.TestCase):
    def test_splits_done_verified_remaining(self) -> None:
        parsed = chronicle.parse_merge_summary(MERGE_BODY)
        self.assertIn("Задача: Починить favicon", parsed["done"])
        self.assertIn("Verify: build=ok", parsed["verified"])
        self.assertEqual(parsed["remaining"], ["—"])
        self.assertEqual(parsed["pr_url"], "https://github.com/o/sandbox/pull/23")
        self.assertEqual(parsed["merge_sha"], "cd0725a0556")

    def test_missing_sections_do_not_raise(self) -> None:
        parsed = chronicle.parse_merge_summary("просто текст")
        self.assertEqual(parsed["done"], [])
        self.assertEqual(parsed["verified"], [])
        self.assertEqual(parsed["remaining"], [])
        self.assertEqual(parsed["pr_url"], "")

    def test_failure_error_extracted(self) -> None:
        self.assertEqual(
            chronicle.parse_failure_error(FAILURE_BODY), "RuntimeError: agent timeout"
        )
        self.assertEqual(chronicle.parse_failure_error("ничего"), "")


class CollectDayFactsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gh = FakeGitHub(
            issues=[
                make_issue(24, "Починить favicon", ["harness:done"],
                           closed_at="2026-12-07T10:00:00Z"),
                make_issue(25, "Старая задача", ["harness:done"],
                           closed_at="2026-12-01T10:00:00Z"),
                make_issue(26, "Упавшая задача", ["harness:failed"],
                           closed_at="2026-12-07T11:00:00Z"),
            ],
            comments={
                24: [{"body": MERGE_BODY, "created_at": "2026-12-07T10:01:00Z",
                      "html_url": "https://github.com/o/core/issues/24#c1"}],
                26: [{"body": FAILURE_BODY, "created_at": "2026-12-07T11:01:00Z",
                      "html_url": "https://github.com/o/core/issues/26#c1"}],
                15: [{"body": VERDICT_BODY, "created_at": "2026-12-07T09:00:00Z",
                      "html_url": "https://github.com/o/core/issues/15#c1",
                      "user": {"login": "bot"}}],
            },
            runs=[{"id": 478, "name": "daily", "status": "completed",
                   "conclusion": "success", "created_at": "2026-12-07T06:00:00Z",
                   "html_url": "https://github.com/o/core/actions/runs/478"}],
        )

    def test_only_issues_closed_that_day(self) -> None:
        facts = facts_for_day(self.gh)
        self.assertEqual([task["number"] for task in facts["tasks"]], [24])
        self.assertEqual([failure["number"] for failure in facts["failures"]], [26])

    def test_task_carries_final_block(self) -> None:
        facts = facts_for_day(self.gh)
        task = facts["tasks"][0]
        self.assertEqual(task["merge_sha"], "cd0725a0556")
        self.assertIn("Задача: Починить favicon", task["done"])
        self.assertIn("Verify: build=ok", task["verified"])
        self.assertIn("PR", task["summary"])

    def test_verdict_and_diary_and_runs(self) -> None:
        facts = facts_for_day(self.gh)
        self.assertEqual(len(facts["verdicts"]), 1)
        self.assertEqual(facts["verdicts"][0]["project"], "sandbox")
        self.assertEqual(facts["verdicts"][0]["verdict"], "done ✅")
        self.assertEqual(len(facts["diary"]), 1)
        self.assertEqual(facts["diary"][0]["kind"], "вердикт тест-юзера")
        self.assertEqual([run["id"] for run in facts["runs"]], [478])

    def test_other_day_has_no_facts(self) -> None:
        facts = facts_for_day(self.gh, OTHER_DAY)
        self.assertEqual(facts["tasks"], [])
        self.assertEqual(facts["runs"], [])

    def test_runs_from_extra_repos(self) -> None:
        """Прогоны target/work-репозиториев попадают в день."""
        gh = FakeGitHub(
            runs=[],
            runs_by_repo={
                "o/core": [{"id": 1, "name": "daily", "created_at": "2026-12-07T06:00:00Z",
                            "html_url": "u1"}],
                "o/lab": [{"id": 2, "name": "agent", "created_at": "2026-12-07T07:00:00Z",
                           "html_url": "u2"}],
            },
        )
        facts = chronicle.collect_day_facts(
            gh, issue_repo="o/core", diary_issue=15, day=DAY, run_repos=["o/lab"]
        )
        self.assertEqual(sorted(run["id"] for run in facts["runs"]), [1, 2])
        repos = {run["repo"] for run in facts["runs"]}
        self.assertEqual(repos, {"o/core", "o/lab"})


class DayFileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gh = FakeGitHub(
            issues=[make_issue(24, "Починить favicon", ["harness:done"],
                               closed_at="2026-12-07T10:00:00Z")],
            comments={24: [{"body": MERGE_BODY, "created_at": "2026-12-07T10:01:00Z"}]},
        )
        self.facts = facts_for_day(self.gh)

    def test_tree_layout_is_month_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = chronicle.write_day(root, self.facts)
            self.assertEqual(path.relative_to(root).as_posix(), "2026-12/2026-12-07.md")
            self.assertTrue(path.is_file())

    def test_idempotent_second_run_updates_same_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = chronicle.write_day(root, self.facts)
            text_first = first.read_text(encoding="utf-8")
            second = chronicle.write_day(root, self.facts)
            text_second = second.read_text(encoding="utf-8")
            self.assertEqual(first, second)
            self.assertEqual(text_first, text_second)
            # ни одного дубля заголовка/секции
            self.assertEqual(text_second.count("### #24"), 1)
            self.assertEqual(text_second.count("## Закрытые задачи"), 1)
            self.assertEqual(len(list(root.rglob("*.md"))), 1)

    def test_idempotent_when_facts_grow(self) -> None:
        """Новый комментарий обновляет файл — старый текст не дублируется."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chronicle.write_day(root, self.facts)
            self.gh.comments[15] = [{
                "body": VERDICT_BODY, "created_at": "2026-12-07T09:00:00Z",
                "html_url": "u",
            }, {
                "body": "# Дневной дайджест 2026-12-07\n\nочередь: 1",
                "created_at": "2026-12-07T07:00:00Z", "html_url": "u2",
            }]
            facts = facts_for_day(self.gh)
            path = chronicle.write_day(root, facts)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count("## Дневник"), 1)
            self.assertIn("дайджест", text)
            self.assertEqual(len(list(root.rglob("*.md"))), 1)

    def test_markdown_has_human_sections(self) -> None:
        text = chronicle.render_day_markdown(self.facts)
        self.assertIn("# Хроника 2026-12-07", text)
        self.assertIn("**Сделано**", text)
        self.assertIn("**Проверено**", text)
        self.assertIn("**Осталось**", text)
        self.assertIn("## Вердикты тестирующего юзера", text)
        self.assertIn("## Прогоны", text)

    def test_parse_day_file_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = chronicle.write_day(root, self.facts)
            day, facts, raw = chronicle.parse_day_file(path)
            self.assertEqual(day, DAY)
            self.assertIsNotNone(facts)
            self.assertEqual(facts["tasks"][0]["number"], 24)
            self.assertIn(chronicle.DAY_MARKER, raw)


class RedactTest(unittest.TestCase):
    def test_env_secret_is_redacted_in_day_file(self) -> None:
        secret = "super-secret-token-value"
        gh = FakeGitHub(
            issues=[make_issue(24, "Задача с токеном " + secret, ["harness:done"],
                               closed_at="2026-12-07T10:00:00Z")],
            comments={24: [{"body": "### Сделано\n\n- " + secret,
                            "created_at": "2026-12-07T10:01:00Z"}]},
        )
        with mock.patch.dict(os.environ, {"CHRONICLE_TEST_TOKEN": secret}):
            facts = facts_for_day(gh)
            text = chronicle.render_day_markdown(facts)
        self.assertNotIn(secret, text)
        self.assertIn("***", text)

    def test_high_confidence_pattern_is_redacted(self) -> None:
        token = "ghp_" + "a" * 30
        gh = FakeGitHub(
            issues=[make_issue(24, "Задача", ["harness:done"],
                               closed_at="2026-12-07T10:00:00Z")],
            comments={24: [{"body": "### Сделано\n\n- " + token,
                            "created_at": "2026-12-07T10:01:00Z"}]},
        )
        facts = facts_for_day(gh)
        text = chronicle.render_day_markdown(facts)
        self.assertNotIn(token, text)
        self.assertIn("***", text)

    def test_site_does_not_leak_secret(self) -> None:
        secret = "nvapi-" + "b" * 40
        gh = FakeGitHub(
            issues=[make_issue(24, "Задача " + secret, ["harness:done"],
                               closed_at="2026-12-07T10:00:00Z")],
        )
        facts = facts_for_day(gh)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chronicle.write_day(root, facts)
            index = chronicle.build_site(root)
            text = index.read_text(encoding="utf-8")
        self.assertNotIn(secret, text)


class SiteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gh = FakeGitHub(
            issues=[make_issue(24, "Починить favicon", ["harness:done"],
                               closed_at="2026-12-07T10:00:00Z")],
            comments={24: [{"body": MERGE_BODY, "created_at": "2026-12-07T10:01:00Z"}]},
        )

    def test_site_has_navigation_and_cards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chronicle.write_day(root, facts_for_day(self.gh, DAY))
            chronicle.write_day(root, facts_for_day(self.gh, OTHER_DAY))
            index = chronicle.build_site(root)
            text = index.read_text(encoding="utf-8")
        self.assertIn("2026-12", text)
        self.assertIn("2026-11", text)
        self.assertIn('id="d-2026-12-07"', text)
        self.assertIn('id="d-2026-11-30"', text)
        self.assertIn("Починить favicon", text)
        # P4.6: навигация по репозиториям, а не по месяцам
        self.assertIn('href="#m-core"', text)
        self.assertIn('href="#d-2026-12-07"', text)

    def test_noisy_workflows_excluded_from_facts(self) -> None:
        gh = FakeGitHub(runs=[
            {"id": 1, "name": "core / health", "status": "completed",
             "conclusion": "success", "created_at": "2026-12-07T06:00:00Z",
             "html_url": "https://github.com/o/core/actions/runs/1"},
            {"id": 2, "name": "ci", "status": "completed",
             "conclusion": "success", "created_at": "2026-12-07T06:01:00Z",
             "html_url": "https://github.com/o/core/actions/runs/2"},
            {"id": 3, "name": "work / agent", "status": "completed",
             "conclusion": "success", "created_at": "2026-12-07T06:02:00Z",
             "html_url": "https://github.com/o/core/actions/runs/3"},
        ])
        facts = facts_for_day(gh)
        names = [r["name"] for r in facts["runs"]]
        self.assertEqual(names, ["work / agent"])

    def test_day_repos_groups_by_repo(self) -> None:
        gh = FakeGitHub(runs_by_repo={
            "o/sandbox": [{"id": 1, "name": "work / agent", "status": "completed",
                           "conclusion": "success", "created_at": "2026-12-07T06:00:00Z",
                           "html_url": "https://github.com/o/sandbox/actions/runs/1"}],
        })
        facts = chronicle.collect_day_facts(
            gh, issue_repo="o/core", diary_issue=15, day=DAY, run_repos=["o/sandbox"]
        )
        self.assertIn("o/sandbox", chronicle.day_repos(facts))

    def test_site_is_self_contained(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chronicle.write_day(root, facts_for_day(self.gh))
            index = chronicle.build_site(root)
            text = index.read_text(encoding="utf-8")
        # без внешних зависимостей: нет ссылок на CDN/шрифты/скрипты
        self.assertNotIn("http://", text)
        self.assertNotIn("https://cdn", text)
        self.assertNotIn("<script src", text)
        self.assertIn("<style>", text)
        # поиск по тексту — встроенный JS
        self.assertIn('id="q"', text)
        self.assertIn("data-search", text)

    def test_site_ignores_non_day_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("# readme\n", encoding="utf-8")
            chronicle.write_day(root, facts_for_day(self.gh))
            index = chronicle.build_site(root)
            text = index.read_text(encoding="utf-8")
        self.assertNotIn("readme", text.lower())

    def test_site_file_is_written_next_to_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            chronicle.write_day(root, facts_for_day(self.gh))
            index = chronicle.build_site(root)
            self.assertEqual(index, root / "index.html")
            self.assertTrue(index.is_file())


class SyncTest(unittest.TestCase):
    def _tree(self, root: Path) -> None:
        chronicle.write_day(root, {
            "date": DAY, "issue_repo": "o/core", "diary_issue": 15,
            "tasks": [], "failures": [], "verdicts": [], "runs": [], "diary": [],
        })

    def test_sync_creates_branch_commit_and_pr(self) -> None:
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = chronicle.sync_tree(
                gh, repo="o/chronicle", root=root, base="main", branch="harness/chronicle"
            )
        paths = [path for path, _ in gh.posts]
        self.assertIn("/repos/o/chronicle/git/blobs", paths)
        self.assertIn("/repos/o/chronicle/git/trees", paths)
        self.assertIn("/repos/o/chronicle/git/commits", paths)
        self.assertIn("/repos/o/chronicle/git/refs", paths)
        self.assertEqual(len(gh.created_pulls), 1)
        pull = gh.created_pulls[0]
        self.assertEqual(pull["head"], "harness/chronicle")
        self.assertEqual(pull["base"], "main")
        self.assertIn("Хроника harness", pull["body"])
        self.assertEqual(result["pr_number"], 7)
        # merge не выполняется
        self.assertNotIn("merge", " ".join(paths))

    def test_sync_force_updates_branch_after_squash_merge(self) -> None:
        """Живой баг (второй прогон 2026-12-08): после squash-merge PR #1
        ветка harness/chronicle указывала на старый коммит, и PATCH ref без
        force отдавал 422 "Update is not a fast forward". Теперь обновление
        существующей ветки всегда форсированное."""
        class StaleBranchGitHub(FakeGitHub):
            def post(self, path: str, data: Any = None, **kwargs: Any) -> Any:
                if path.endswith("/git/refs"):
                    raise GitHubError(422, "Update is not a fast forward")
                return super().post(path, data, **kwargs)

        gh = StaleBranchGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = chronicle.sync_tree(
                gh, repo="o/chronicle", root=root, base="main", branch="harness/chronicle"
            )
        self.assertEqual(result["pr_number"], 7)
        ref_patches = [
            (path, data) for path, data in gh.patches
            if path.endswith("/git/refs/heads/harness/chronicle")
        ]
        self.assertEqual(len(ref_patches), 1)
        self.assertEqual(ref_patches[0][1]["sha"], "new-commit-sha")
        self.assertIs(ref_patches[0][1]["force"], True)

    def test_sync_merge_squashes_own_pr(self) -> None:
        """Автономный режим (2026-12-08): sync --merge мержит свой PR."""
        class MergeGitHub(FakeGitHub):
            def __init__(self, **kwargs: Any) -> None:
                super().__init__(**kwargs)
                self.puts: list[tuple[str, Any]] = []

            def put(self, path: str, data: Any = None, **kwargs: Any) -> Any:
                self.puts.append((path, data))
                return {"merged": True}

        gh = MergeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            with mock.patch.object(chronicle, "GitHub", return_value=gh):
                rc = chronicle.main([
                    "sync", "--out", str(root), "--repo", "o/chronicle", "--merge",
                ])
        self.assertEqual(rc, 0)
        self.assertEqual(gh.puts, [("/repos/o/chronicle/pulls/7/merge", {"merge_method": "squash"})])

    def test_sync_merge_failure_leaves_pr_open(self) -> None:
        """Merge не прошёл (dirty) — прогон не падает, PR остаётся открытым."""
        class DirtyGitHub(FakeGitHub):
            def put(self, path: str, data: Any = None, **kwargs: Any) -> Any:
                raise GitHubError(405, "Pull Request is not mergeable")

        gh = DirtyGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            with mock.patch.object(chronicle, "GitHub", return_value=gh):
                rc = chronicle.main([
                    "sync", "--out", str(root), "--repo", "o/chronicle", "--merge",
                ])
        self.assertEqual(rc, 0)
        self.assertEqual(len(gh.created_pulls), 1)

    def test_sync_does_not_publish_unmanaged_files(self) -> None:
        """В репозиторий-хронику идут только месячные md и index.html."""
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            (root / "README.md").write_text("# владелец\n", encoding="utf-8")
            (root / ".github").mkdir()
            (root / ".github" / "pages.yml").write_text("on: push\n", encoding="utf-8")
            result = chronicle.sync_tree(
                gh, repo="o/chronicle", root=root, branch="harness/chronicle"
            )
        self.assertEqual(result["files"], ["2026-12/2026-12-07.md"])
        blob_paths = [
            data.get("content")
            for path, data in gh.posts
            if path.endswith("/git/blobs")
        ]
        self.assertEqual(len(blob_paths), 1)

    def test_sync_keeps_remote_days_missing_locally(self) -> None:
        """Ежедневный прогон не стирает историю: sync аддитивен."""
        gh = FakeGitHub(tree=[
            {"path": "2026-11/2026-11-30.md", "type": "blob", "sha": "old-sha"},
            {"path": "README.md", "type": "blob", "sha": "readme-sha"},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = chronicle.sync_tree(gh, repo="o/chronicle", root=root)
        self.assertEqual(result["removed"], [])
        tree_payload = next(
            data for path, data in gh.posts if path.endswith("/git/trees")
        )
        deleted = [
            entry["path"] for entry in tree_payload["tree"]
            if entry.get("sha") is None
        ]
        self.assertEqual(deleted, [])

    def test_sync_prune_removes_remote_days(self) -> None:
        """Удаление — только явным --prune."""
        gh = FakeGitHub(tree=[
            {"path": "2026-11/2026-11-30.md", "type": "blob", "sha": "old-sha"},
        ])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = chronicle.sync_tree(gh, repo="o/chronicle", root=root, prune=True)
        self.assertEqual(result["removed"], ["2026-11/2026-11-30.md"])
        tree_payload = next(
            data for path, data in gh.posts if path.endswith("/git/trees")
        )
        deleted = [
            entry["path"] for entry in tree_payload["tree"]
            if entry.get("sha") is None
        ]
        self.assertEqual(deleted, ["2026-11/2026-11-30.md"])

    def test_sync_refuses_secret_content(self) -> None:
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "2026-12").mkdir(parents=True)
            (root / "2026-12" / "2026-12-07.md").write_text(
                "токен ghp_" + "c" * 30 + "\n", encoding="utf-8"
            )
            with self.assertRaises(HarnessError):
                chronicle.sync_tree(gh, repo="o/chronicle", root=root)
        self.assertEqual(gh.posts, [])

    def test_sync_pr_body_lists_published_files(self) -> None:
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            chronicle.sync_tree(gh, repo="o/chronicle", root=root)
        body = gh.created_pulls[0]["body"]
        self.assertIn("2026-12/2026-12-07.md", body)
        self.assertIn("Файлов опубликовано: 1", body)

    def test_sync_empty_tree_fails_closed(self) -> None:
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(HarnessError):
                chronicle.sync_tree(gh, repo="o/chronicle", root=Path(tmp))

    def test_sync_reuses_open_pull(self) -> None:
        gh = FakeGitHub(pulls=[{"number": 9, "html_url": "https://x/9"}])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = chronicle.sync_tree(
                gh, repo="o/chronicle", root=root, branch="harness/chronicle"
            )
        self.assertEqual(gh.created_pulls, [])
        self.assertEqual(result["pr_number"], 9)
        self.assertFalse(result["pr_created"])

    def test_dry_run_does_not_call_write_api(self) -> None:
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._tree(root)
            result = chronicle.sync_tree(
                gh, repo="o/chronicle", root=root, dry_run=True
            )
        self.assertEqual(gh.posts, [])
        self.assertTrue(result["dry_run"])
        self.assertIn("2026-12/2026-12-07.md", result["files"])

    def test_resolve_repo_uses_default_owner(self) -> None:
        self.assertEqual(
            chronicle.resolve_repo("harness-chronicle", default_owner="org"),
            "org/harness-chronicle",
        )
        self.assertEqual(
            chronicle.resolve_repo("other/harness-chronicle", default_owner="org"),
            "other/harness-chronicle",
        )
        with self.assertRaises(HarnessError):
            chronicle.resolve_repo("")


class CliTest(unittest.TestCase):
    def _gh(self) -> FakeGitHub:
        return FakeGitHub(
            issues=[make_issue(24, "Починить favicon", ["harness:done"],
                               closed_at="2026-12-07T10:00:00Z")],
            comments={24: [{"body": MERGE_BODY, "created_at": "2026-12-07T10:01:00Z"}]},
        )

    def test_day_cli_writes_file(self) -> None:
        gh = self._gh()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "chronicle"
            with mock.patch.object(chronicle, "GitHub", return_value=gh):
                code = chronicle.main([
                    "day", "--issue-repo", "o/core", "--diary-issue", "15",
                    "--date", DAY, "--out", str(out),
                ])
            self.assertEqual(code, 0)
            self.assertTrue((out / "2026-12" / "2026-12-07.md").is_file())

    def test_day_cli_json_output(self) -> None:
        gh = self._gh()
        import contextlib
        import io

        buffer = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(chronicle, "GitHub", return_value=gh), \
                    contextlib.redirect_stdout(buffer):
                code = chronicle.main([
                    "day", "--issue-repo", "o/core", "--date", DAY,
                    "--out", str(Path(tmp) / "chronicle"), "--json",
                ])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue().split("\nchronicle day written")[0])
        self.assertEqual(payload["date"], DAY)

    def test_site_cli_writes_index(self) -> None:
        gh = self._gh()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "chronicle"
            with mock.patch.object(chronicle, "GitHub", return_value=gh):
                chronicle.main([
                    "day", "--issue-repo", "o/core", "--date", DAY, "--out", str(out),
                ])
                code = chronicle.main(["site", "--out", str(out)])
            self.assertEqual(code, 0)
            self.assertTrue((out / "index.html").is_file())

    def test_sync_cli_dry_run(self) -> None:
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "chronicle"
            (out / "2026-12").mkdir(parents=True)
            (out / "2026-12" / "2026-12-07.md").write_text("# day\n", encoding="utf-8")
            with mock.patch.object(chronicle, "GitHub", return_value=gh):
                code = chronicle.main([
                    "sync", "--out", str(out), "--repo", "o/chronicle", "--dry-run",
                ])
        self.assertEqual(code, 0)
        self.assertEqual(gh.posts, [])

    def test_invalid_date_is_error(self) -> None:
        gh = self._gh()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(chronicle, "GitHub", return_value=gh):
                code = chronicle.main([
                    "day", "--issue-repo", "o/core", "--date", "07.12.2026",
                    "--out", str(Path(tmp) / "chronicle"),
                ])
        self.assertEqual(code, 1)

    def test_missing_subcommand_is_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            chronicle.main([])
        self.assertEqual(ctx.exception.code, 2)

    def test_chronicle_repo_from_env(self) -> None:
        with mock.patch.dict(os.environ, {"HARNESS_CHRONICLE_REPO": "org/other"}):
            parser = chronicle.build_parser()
            args = parser.parse_args(["sync"])
        self.assertEqual(args.repo, "org/other")

    def test_run_repo_option_is_repeatable(self) -> None:
        parser = chronicle.build_parser()
        args = parser.parse_args([
            "day", "--run-repo", "o/lab", "--run-repo", "o/fain",
        ])
        self.assertEqual(args.run_repo, ["o/lab", "o/fain"])

    def test_sync_prune_is_opt_in(self) -> None:
        parser = chronicle.build_parser()
        self.assertFalse(parser.parse_args(["sync"]).prune)
        self.assertTrue(parser.parse_args(["sync", "--prune"]).prune)

    def test_sync_cli_publishes_managed_files_only(self) -> None:
        gh = FakeGitHub()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "chronicle"
            (out / "2026-12").mkdir(parents=True)
            (out / "2026-12" / "2026-12-07.md").write_text("# day\n", encoding="utf-8")
            (out / "README.md").write_text("# не наше\n", encoding="utf-8")
            with mock.patch.object(chronicle, "GitHub", return_value=gh):
                code = chronicle.main([
                    "sync", "--out", str(out), "--repo", "o/chronicle",
                ])
        self.assertEqual(code, 0)
        self.assertEqual(len(gh.created_pulls), 1)
        self.assertIn("2026-12/2026-12-07.md", gh.created_pulls[0]["body"])
        self.assertNotIn("README.md", gh.created_pulls[0]["body"])


if __name__ == "__main__":
    unittest.main()
