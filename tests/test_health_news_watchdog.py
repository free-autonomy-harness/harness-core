from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts import health
from scripts.common import GitHubError


class FakeGitHub:
    def __init__(self, runs: list[dict] | None = None, *, error: GitHubError | None = None):
        self.runs = runs or []
        self.error = error
        self.gets: list[str] = []
        self.dispatches: list[tuple[str, str, str, dict[str, str]]] = []

    def get(self, path: str, **kwargs):
        self.gets.append(path)
        if self.error is not None:
            raise self.error
        return {"workflow_runs": self.runs}

    def dispatch_workflow(self, repo, workflow, ref, inputs):
        self.dispatches.append((repo, workflow, ref, dict(inputs)))


class NewsWatchdogTest(unittest.TestCase):
    now = datetime(2026, 12, 11, 14, 0, tzinfo=timezone.utc)

    def run_watchdog(
        self,
        api: FakeGitHub,
        *,
        env_overrides: dict[str, str] | None = None,
        **kwargs,
    ):
        env = {
            "NEWS_WATCHDOG": "1",
            "NEWS_REPO": "owner/fain",
            "NEWS_BRANCH": "main",
            "NEWS_STALE_MINUTES": "",
        }
        if env_overrides:
            env.update(env_overrides)
        with mock.patch.dict(health.os.environ, env, clear=False):
            return health.news_watchdog(api, now=self.now, **kwargs)

    def test_stale_successful_run_kicks_exactly_once(self) -> None:
        api = FakeGitHub(
            [
                {
                    "name": "Update news",
                    "status": "completed",
                    "conclusion": "success",
                    "updated_at": "2026-12-11T12:00:00Z",
                }
            ]
        )

        result = self.run_watchdog(api)

        self.assertIn("stale → kicked", result or "")
        self.assertEqual(
            api.dispatches,
            [("owner/fain", "news-update.yml", "main", {"bootstrap": "off"})],
        )

    def test_fresh_successful_run_does_not_kick(self) -> None:
        api = FakeGitHub(
            [
                {
                    "name": "Update news",
                    "status": "completed",
                    "conclusion": "success",
                    "updated_at": "2026-12-11T13:00:00Z",
                }
            ]
        )

        result = self.run_watchdog(api)

        self.assertIsNone(result)
        self.assertEqual(api.dispatches, [])

    def test_default_threshold_is_ninety_minutes(self) -> None:
        self.assertEqual(health.DEFAULT_NEWS_STALE_MINUTES, 90)

    def test_default_threshold_kicks_after_ninety_one_minutes(self) -> None:
        api = FakeGitHub(
            [
                {
                    "name": "Update news",
                    "status": "completed",
                    "conclusion": "success",
                    "updated_at": "2026-12-11T12:29:00Z",
                }
            ]
        )

        result = self.run_watchdog(api)

        self.assertIn("stale → kicked", result or "")
        self.assertEqual(len(api.dispatches), 1)

    def test_news_stale_minutes_environment_override_still_works(self) -> None:
        api = FakeGitHub(
            [
                {
                    "name": "Update news",
                    "status": "completed",
                    "conclusion": "success",
                    "updated_at": "2026-12-11T12:29:00Z",
                }
            ]
        )

        # The default threshold is 90 minutes, but an explicit override is
        # still honored by the watchdog.
        result = self.run_watchdog(api, env_overrides={"NEWS_STALE_MINUTES": "120"})

        self.assertIsNone(result)
        self.assertEqual(api.dispatches, [])

    def test_queued_or_in_progress_run_does_not_kick(self) -> None:
        for status in ("queued", "in_progress"):
            with self.subTest(status=status):
                api = FakeGitHub(
                    [
                        {
                            "name": "Update news",
                            "status": status,
                            "conclusion": None,
                            "updated_at": "2026-12-11T13:00:00Z",
                        }
                    ]
                )

                result = self.run_watchdog(api)

                self.assertIn("active news-update run", result or "")
                self.assertEqual(api.dispatches, [])

    def test_other_workflow_active_run_does_not_block_news_watchdog(self) -> None:
        api = FakeGitHub(
            [
                {
                    "name": "Pages build and deployment",
                    "status": "in_progress",
                    "conclusion": None,
                    "updated_at": "2026-12-11T13:00:00Z",
                },
                {
                    "name": "Update news",
                    "status": "completed",
                    "conclusion": "success",
                    "updated_at": "2026-12-11T10:00:00Z",
                },
            ]
        )

        self.run_watchdog(api)

        self.assertEqual(len(api.dispatches), 1)

    def test_actions_api_403_and_404_are_fail_soft(self) -> None:
        for status in (403, 404):
            with self.subTest(status=status):
                api = FakeGitHub(
                    error=GitHubError(status, "denied", "https://api.github.com/test")
                )

                result = self.run_watchdog(api)

                self.assertIn("warning", result or "")
                self.assertIn(str(status), result or "")
                self.assertEqual(api.dispatches, [])

    def test_main_survives_actions_api_403_and_404(self) -> None:
        for status in (403, 404):
            with self.subTest(status=status):
                api = mock.Mock()
                api.get_variable.return_value = None
                api.list_issues.return_value = []
                api.get.side_effect = GitHubError(
                    status, "denied", "https://api.github.com/test"
                )
                with mock.patch.object(health, "GitHub", return_value=api), mock.patch.dict(
                    health.os.environ,
                    {
                        "GITHUB_REPOSITORY": "owner/core",
                        "NEWS_WATCHDOG": "1",
                        "NEWS_REPO": "owner/fain",
                    },
                    clear=False,
                ):
                    self.assertEqual(health.main(), 0)

    def test_dispatch_403_and_404_are_fail_soft(self) -> None:
        for status in (403, 404):
            with self.subTest(status=status):
                api = FakeGitHub(
                    [
                        {
                            "name": "Update news",
                            "status": "completed",
                            "conclusion": "success",
                            "updated_at": "2026-12-11T10:00:00Z",
                        }
                    ]
                )

                def fail_dispatch(repo, workflow, ref, inputs):
                    raise GitHubError(status, "denied", "https://api.github.com/test")

                api.dispatch_workflow = fail_dispatch  # type: ignore[method-assign]

                result = self.run_watchdog(api)

                self.assertIn("dispatch failed", result or "")
                self.assertIn(str(status), result or "")

    def test_news_watchdog_zero_disables_without_api_calls(self) -> None:
        api = FakeGitHub([])

        with mock.patch.dict(
            health.os.environ,
            {"NEWS_WATCHDOG": "0", "NEWS_REPO": "owner/fain"},
            clear=False,
        ):
            result = health.news_watchdog(api, now=self.now)

        self.assertIsNone(result)
        self.assertEqual(api.gets, [])
        self.assertEqual(api.dispatches, [])

    def test_manifest_is_default_target_repo(self) -> None:
        with mock.patch.dict(
            health.os.environ,
            {"NEWS_WATCHDOG": "1", "NEWS_REPO": "", "NEWS_BRANCH": ""},
            clear=False,
        ):
            repo, branch = health._news_repo_and_branch()

        self.assertEqual(repo, "free-autonomy-harness/fain")
        self.assertEqual(branch, "main")


if __name__ == "__main__":
    unittest.main()
