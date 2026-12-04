"""Тесты A5 groundwork: план создания репо и клиент GitHub — без сети."""
from __future__ import annotations

import io
import json
import unittest
import urllib.error
from unittest import mock

from scripts.repo_new import (
    GitHub,
    RepoError,
    plan_repo_bootstrap,
    validate_repo_name,
)


def _mock_response(payload: bytes):
    """Ответ urlopen, пригодный для использования в `with`."""
    resp = mock.MagicMock()
    resp.__enter__.return_value = resp
    resp.read.return_value = payload
    return resp


class ValidateRepoNameTest(unittest.TestCase):
    def test_valid_names(self) -> None:
        for name in ("app-vite", "a1", "task.42", "x_y", "  task-1  "):
            self.assertEqual(validate_repo_name(name), name.strip())

    def test_single_char_is_too_short(self) -> None:
        # Первый символ + минимум ещё один: одиночный символ запрещён.
        with self.assertRaises(RepoError):
            validate_repo_name("a")

    def test_empty_rejected(self) -> None:
        with self.assertRaises(RepoError):
            validate_repo_name("")
        with self.assertRaises(RepoError):
            validate_repo_name("   ")

    def test_uppercase_rejected(self) -> None:
        with self.assertRaises(RepoError):
            validate_repo_name("My-Task")
        with self.assertRaises(RepoError):
            validate_repo_name("TASK")

    def test_internal_space_rejected(self) -> None:
        with self.assertRaises(RepoError):
            validate_repo_name("my task")

    def test_too_long_rejected(self) -> None:
        # 39 символов — граница (1 + 38), ещё допустимо; 40 — уже нет.
        self.assertEqual(validate_repo_name("a" * 39), "a" * 39)
        with self.assertRaises(RepoError):
            validate_repo_name("a" * 40)

    def test_leading_dot_rejected(self) -> None:
        with self.assertRaises(RepoError):
            validate_repo_name(".task")

    def test_leading_hyphen_rejected(self) -> None:
        with self.assertRaises(RepoError):
            validate_repo_name("-task")

    def test_error_mentions_expected_format(self) -> None:
        with self.assertRaisesRegex(RepoError, "a-z0-9"):
            validate_repo_name("Bad!")


class PlanRepoBootstrapTest(unittest.TestCase):
    def plan(self, **kwargs):
        kwargs.setdefault("org", "acme")
        kwargs.setdefault("alias", "vite-app")
        return plan_repo_bootstrap("app-vite", **kwargs)

    def test_steps_in_order(self) -> None:
        ids = [step["id"] for step in self.plan()["steps"]]
        self.assertEqual(
            ids, ["create_repo", "settings", "labels", "variables", "first_issue"]
        )
        self.assertEqual(ids[0], "create_repo")
        self.assertEqual(ids[-1], "first_issue")

    def test_first_issue_contains_done_when_with_checkable_criterion(self) -> None:
        body = self.plan()["first_issue"]["body"]
        self.assertIn("Done when", body)
        # Критерий проверяемый: конкретная команда и ожидаемый HTTP-код.
        self.assertIn("curl", body)
        self.assertIn("200", body)
        self.assertTrue(self.plan()["first_issue"]["title"])

    def test_first_issue_lives_in_core_not_in_target_repo(self) -> None:
        # Живой баг A5: задача в target-репо осиротела — dispatch читает только
        # core. Значит первое issue обязано жить в <org>/harness-core.
        plan = self.plan()
        issue = plan["first_issue"]
        self.assertEqual(issue["repo"], "acme/harness-core")
        step = next(s for s in plan["steps"] if s["id"] == "first_issue")
        self.assertEqual(step["repo"], "acme/harness-core")
        self.assertNotEqual(issue["repo"], plan["full_name"])
        self.assertEqual(plan["issue_repo"], "acme/harness-core")

    def test_first_issue_labels_are_task_and_target(self) -> None:
        labels = self.plan()["first_issue"]["labels"]
        self.assertIn("harness:task", labels)
        self.assertIn("target:vite-app", labels)

    def test_first_issue_title_starts_with_alias(self) -> None:
        title = self.plan()["first_issue"]["title"]
        self.assertTrue(title.startswith("[vite-app] "), title)

    def test_first_issue_body_names_target_repo_and_live_url(self) -> None:
        body = self.plan()["first_issue"]["body"]
        self.assertIn("acme/app-vite", body)  # target-репо
        self.assertIn("https://acme.github.io/app-vite/", body)  # живой URL
        # Owner известен — заглушки OWNER в теле быть не должно.
        self.assertNotIn("OWNER", body)

    def test_issue_repo_can_be_overridden(self) -> None:
        plan = self.plan(issue_repo="other/harness-core")
        self.assertEqual(plan["first_issue"]["repo"], "other/harness-core")
        step = next(s for s in plan["steps"] if s["id"] == "first_issue")
        self.assertEqual(step["repo"], "other/harness-core")

    def test_labels_include_harness_task_and_backlog(self) -> None:
        names = [x["name"] for x in self.plan()["labels"]]
        self.assertIn("harness:task", names)
        self.assertIn("harness:backlog", names)
        self.assertIn("allow-tests", names)
        self.assertIn("allow-deps", names)

    def test_labels_only_from_harness_and_allow_families(self) -> None:
        for label in self.plan()["labels"]:
            self.assertGreater(len(label["name"]), 0)
            self.assertTrue(
                label["name"].startswith("harness:")
                or label["name"].startswith("allow-")
            )
            self.assertRegex(label["color"], r"^[0-9A-Fa-f]{6}$")

    def test_variables_are_harness_placeholders(self) -> None:
        variables = {v["name"]: v["value"] for v in self.plan()["variables"]}
        self.assertTrue(variables)
        for key in variables:
            self.assertTrue(key.startswith("HARNESS_"))
        self.assertEqual(variables["HARNESS_TARGET"], "vite-app")
        self.assertEqual(variables["HARNESS_TEMPLATE"], "vite")

    def test_full_name_uses_org(self) -> None:
        plan = self.plan()
        self.assertEqual(plan["full_name"], "acme/app-vite")
        self.assertEqual(plan["steps"][0]["repo"], "acme/app-vite")

    def test_default_template_is_vite(self) -> None:
        plan = plan_repo_bootstrap("app-vite", org="acme", alias="t")
        self.assertEqual(plan["template"], "vite")

    def test_without_org_full_name_is_bare_name(self) -> None:
        plan = plan_repo_bootstrap("app-vite", org="", alias="t")
        self.assertEqual(plan["full_name"], "app-vite")

    def test_plan_is_pure_no_network(self) -> None:
        with mock.patch(
            "urllib.request.urlopen", side_effect=AssertionError("no network")
        ):
            plan = plan_repo_bootstrap("app-vite", org="acme", alias="vite")
        self.assertTrue(plan["steps"])

    def test_invalid_name_rejected(self) -> None:
        with self.assertRaises(RepoError):
            plan_repo_bootstrap("Bad Name", org="acme", alias="t")

    def test_invalid_alias_rejected(self) -> None:
        with self.assertRaises(RepoError):
            plan_repo_bootstrap("app", org="acme", alias="Bad Alias")


class SyncMethodsTest(unittest.TestCase):
    """Синхронные шаги: настоящий GitHub с подменёнными HTTP-методами."""

    def test_ensure_label_ignores_422(self) -> None:
        gh = GitHub(token="t0k")
        gh.post = mock.Mock(side_effect=RepoError.api(422, "already_exists", "u"))
        self.assertEqual(gh.ensure_label("o/r", "harness:task", "1D76DB", "d"), "exists")
        gh.post.assert_called_once()

    def test_ensure_label_ignores_409(self) -> None:
        gh = GitHub(token="t0k")
        gh.post = mock.Mock(side_effect=RepoError.api(409, "conflict", "u"))
        self.assertEqual(gh.ensure_label("o/r", "x", "ededed"), "exists")

    def test_ensure_label_reraises_other_errors(self) -> None:
        gh = GitHub(token="t0k")
        gh.post = mock.Mock(side_effect=RepoError.api(404, "no repo", "u"))
        with self.assertRaises(RepoError):
            gh.ensure_label("o/r", "x", "ededed")

    def test_ensure_label_created_on_success(self) -> None:
        gh = GitHub(token="t0k")
        gh.post = mock.Mock(return_value={"name": "x"})
        self.assertEqual(gh.ensure_label("o/r", "x", "ededed"), "created")

    def test_put_repo_variable_creates_with_post(self) -> None:
        gh = GitHub(token="t0k")
        gh.post = mock.Mock(return_value=None)
        gh.patch = mock.Mock()
        self.assertEqual(gh.put_repo_variable("o/r", "HARNESS_TARGET", "v"), "created")
        gh.post.assert_called_once_with(
            "/repos/o/r/actions/variables",
            {"name": "HARNESS_TARGET", "value": "v"},
        )
        gh.patch.assert_not_called()

    def test_put_repo_variable_409_falls_back_to_patch(self) -> None:
        gh = GitHub(token="t0k")
        gh.post = mock.Mock(side_effect=RepoError.api(409, "already exists", "u"))
        gh.patch = mock.Mock(return_value=None)
        self.assertEqual(gh.put_repo_variable("o/r", "HARNESS_TARGET", "v2"), "updated")
        gh.patch.assert_called_once_with(
            "/repos/o/r/actions/variables/HARNESS_TARGET",
            {"value": "v2"},
        )

    def test_put_repo_variable_reraises_other_errors(self) -> None:
        gh = GitHub(token="t0k")
        gh.post = mock.Mock(side_effect=RepoError.api(403, "forbidden", "u"))
        gh.patch = mock.Mock()
        with self.assertRaises(RepoError):
            gh.put_repo_variable("o/r", "X", "v")
        gh.patch.assert_not_called()


class GitHubHttpTest(unittest.TestCase):
    """Проверка путей/заголовков через подмену urlopen — реальных запросов нет."""

    def test_request_sends_required_headers(self) -> None:
        gh = GitHub(token="t0k")
        resp = _mock_response(b'{"full_name": "o/r"}')
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            gh.get_repo("o/r")
        req = urlopen.call_args.args[0]
        self.assertTrue(req.full_url.endswith("/repos/o/r"))
        headers = {key.lower(): value for key, value in req.header_items()}
        self.assertEqual(headers["authorization"], "Bearer t0k")
        self.assertEqual(headers["accept"], "application/vnd.github+json")
        self.assertEqual(headers["user-agent"], "free-autonomy-harness")
        self.assertEqual(headers["x-github-api-version"], "2022-11-28")

    def test_no_token_omits_authorization(self) -> None:
        gh = GitHub(token="")
        resp = _mock_response(b"{}")
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            gh.get_repo("o/r")
        req = urlopen.call_args.args[0]
        headers = {key.lower(): value for key, value in req.header_items()}
        self.assertNotIn("authorization", headers)

    def test_create_repo_in_org_posts_name_description_private(self) -> None:
        gh = GitHub(token="t0k")
        resp = _mock_response(b'{"full_name": "acme/app"}')
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            repo = gh.create_repo("app", description="d", private=False, org="acme")
        self.assertEqual(repo["full_name"], "acme/app")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertTrue(req.full_url.endswith("/orgs/acme/repos"))
        self.assertEqual(
            json.loads(req.data),
            {"name": "app", "description": "d", "private": False},
        )

    def test_create_repo_without_org_posts_to_user(self) -> None:
        gh = GitHub(token="t0k")
        resp = _mock_response(b'{"full_name": "me/app"}')
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            gh.create_repo("app")
        req = urlopen.call_args.args[0]
        self.assertTrue(req.full_url.endswith("/user/repos"))

    def test_create_issue_sends_labels(self) -> None:
        gh = GitHub(token="t0k")
        resp = _mock_response(b'{"number": 1}')
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            gh.create_issue("o/r", "T", "B", labels=["harness:task"])
        req = urlopen.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertTrue(req.full_url.endswith("/repos/o/r/issues"))
        self.assertEqual(
            json.loads(req.data),
            {"title": "T", "body": "B", "labels": ["harness:task"]},
        )

    def test_create_issue_without_labels_omits_field(self) -> None:
        gh = GitHub(token="t0k")
        resp = _mock_response(b'{"number": 1}')
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            gh.create_issue("o/r", "T", "B")
        req = urlopen.call_args.args[0]
        # Поле labels не отправляется, когда оно не передано.
        self.assertEqual(json.loads(req.data), {"title": "T", "body": "B"})

    def test_list_labels_reads_pages(self) -> None:
        gh = GitHub(token="t0k")
        first = _mock_response(json.dumps([{"name": "a"}] * 100).encode())
        second = _mock_response(json.dumps([{"name": "b"}]).encode())
        with mock.patch(
            "urllib.request.urlopen", side_effect=[first, second]
        ) as urlopen:
            labels = gh.list_labels("o/r")
        self.assertEqual(len(labels), 101)
        self.assertIn("page=2", urlopen.call_args_list[1].args[0].full_url)

    def test_http_error_becomes_repo_error(self) -> None:
        gh = GitHub(token="t0k")
        err = urllib.error.HTTPError(
            "https://api.github.com/repos/o/r", 404, "Not Found", {}, io.BytesIO(b"{}")
        )
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaisesRegex(RepoError, r"GitHub API 404"):
                gh.get_repo("o/r")


if __name__ == "__main__":
    unittest.main()
