"""P4.2: отдельный токен/repo для harness-event в harness-integrations.

GH_TOKEN в daily — App-токен со scope только на core; repository_dispatch
во внешний репо отвечал бы 403. Фиксируется: выбор токена (dedicated,
пустой = skip, fallback только по явному флагу), fail-soft 403/404 в
kick_integrations и статическая проводка workflow daily.yml (отдельный
token-step, core-token не расширяется на внешний репо).
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import daily  # noqa: E402
import yaml  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "daily.yml"


class CredentialsTest(unittest.TestCase):
    def test_dedicated_token_and_repo_preferred(self) -> None:
        env = {
            "INTEGRATIONS_GH_TOKEN": "int-tok",
            "INTEGRATIONS_REPO": "o/harness-integrations",
            "GH_TOKEN": "core-tok",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(
                daily.integrations_credentials(), ("int-tok", "o/harness-integrations")
            )

    def test_empty_dedicated_token_is_explicit_skip_without_fallback(self) -> None:
        """Workflow передаёт переменную всегда: пустая = коннектор отключён."""
        env = {"INTEGRATIONS_GH_TOKEN": "", "GH_TOKEN": "core-tok"}
        with mock.patch.dict(os.environ, env, clear=True):
            token, _ = daily.integrations_credentials()
        self.assertEqual(token, "")

    def test_fallback_to_core_token_only_with_explicit_flag(self) -> None:
        env = {"GH_TOKEN": "core-tok"}
        with mock.patch.dict(os.environ, env, clear=True):
            token, _ = daily.integrations_credentials()
        self.assertEqual(token, "")
        env["INTEGRATIONS_ALLOW_CORE_TOKEN"] = "true"
        with mock.patch.dict(os.environ, env, clear=True):
            token, _ = daily.integrations_credentials()
        self.assertEqual(token, "core-tok")

    def test_repo_unset_is_default_empty_is_skip(self) -> None:
        with mock.patch.dict(os.environ, {"INTEGRATIONS_GH_TOKEN": "t"}, clear=True):
            _, repo = daily.integrations_credentials()
        self.assertEqual(repo, "free-autonomy-harness/harness-integrations")
        env = {"INTEGRATIONS_GH_TOKEN": "t", "INTEGRATIONS_REPO": ""}
        with mock.patch.dict(os.environ, env, clear=True):
            _, repo = daily.integrations_credentials()
        self.assertEqual(repo, "")


class KickIntegrationsTest(unittest.TestCase):
    def test_dispatch_uses_dedicated_token_repo_and_payload(self) -> None:
        calls: list[tuple[str, str, dict]] = []

        class FakeGitHub:
            def __init__(self, token: str = "") -> None:
                self.token = token

            def dispatch_event(self, repo: str, payload: dict) -> None:
                calls.append((repo, self.token, payload))

        env = {
            "INTEGRATIONS_GH_TOKEN": "int-tok",
            "INTEGRATIONS_REPO": "o/harness-integrations",
        }
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(daily, "GitHub", FakeGitHub):
                daily.kick_integrations("daily_digest", "Дайджест", detail="d", url="u")
        self.assertEqual(len(calls), 1)
        repo, token, payload = calls[0]
        self.assertEqual((repo, token), ("o/harness-integrations", "int-tok"))
        self.assertEqual(payload["event_type"], "harness-event")
        self.assertEqual(
            payload["client_payload"],
            {"type": "daily_digest", "title": "Дайджест", "detail": "d", "url": "u"},
        )

    def test_skip_without_token_or_repo(self) -> None:
        for env in (
            {"INTEGRATIONS_GH_TOKEN": ""},
            {"INTEGRATIONS_GH_TOKEN": "t", "INTEGRATIONS_REPO": ""},
        ):
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(daily, "GitHub") as fake:
                    daily.kick_integrations("daily_digest", "t")
                fake.assert_not_called()

    def test_http_403_404_fail_soft(self) -> None:
        """403/404 от внешнего репо не поднимаются и не роняют daily."""
        for code in (403, 404):
            with self.subTest(code=code):
                env = {"INTEGRATIONS_GH_TOKEN": "t", "INTEGRATIONS_REPO": "o/i"}
                with mock.patch.dict(os.environ, env, clear=True):
                    with mock.patch.object(
                        daily.GitHub,
                        "dispatch_event",
                        side_effect=daily.GitHubError(f"GitHub API {code} for url"),
                    ):
                        daily.kick_integrations("daily_digest", "t")  # не должно подниматься

    def test_network_error_fail_soft(self) -> None:
        env = {"INTEGRATIONS_GH_TOKEN": "t", "INTEGRATIONS_REPO": "o/i"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch.object(
                daily.GitHub, "dispatch_event", side_effect=OSError("network down")
            ):
                daily.kick_integrations("daily_digest", "t")  # не должно подниматься

    def test_cli_main_kicks_integrations_fail_soft(self) -> None:
        """kick_integrations вызывается из main(); его сбой не меняет exit code."""
        calls: list[tuple[str, str, dict]] = []

        class FakeGitHub:
            def __init__(self, token: str = "") -> None:
                pass

            def dispatch_event(self, repo: str, payload: dict) -> None:
                calls.append((repo, payload))

            def list_issues(self, *a, **k):
                return []

            def issue_comments(self, *a, **k):
                return []

            def list_workflow_runs(self, *a, **k):
                return {"workflow_runs": []}

        env = {"INTEGRATIONS_GH_TOKEN": "int-tok", "INTEGRATIONS_REPO": "o/harness-integrations"}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "digest.md"
            with mock.patch.dict(os.environ, env, clear=False):
                with mock.patch.object(daily, "GitHub", FakeGitHub):
                    code = daily.main(
                        ["--issue-repo", "o/core", "--target-repo", "o/sandbox", "--out", str(out)]
                    )
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        repo, payload = calls[0]
        self.assertEqual(repo, "o/harness-integrations")
        self.assertEqual(payload["event_type"], "harness-event")
        self.assertEqual(payload["client_payload"]["type"], "daily_digest")


class DailyWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        cls.steps = cls.doc["jobs"]["daily"]["steps"]
        cls.resolve = next(s for s in cls.steps if s.get("id") == "integrations")
        cls.token = next(s for s in cls.steps if s.get("id") == "integrations-token")
        cls.core_token = next(s for s in cls.steps if s.get("id") == "core-token")
        cls.digest = next(s for s in cls.steps if (s.get("name") or "").startswith("Daily digest"))

    def test_token_step_is_separate_and_minimal(self) -> None:
        with_ = self.token["with"]
        self.assertTrue(str(self.token.get("uses", "")).startswith("actions/create-github-app-token"))
        self.assertEqual(with_["owner"], "${{ github.repository_owner }}")
        # repositories — только имя без owner, из resolve-шага.
        self.assertEqual(with_["repositories"], "${{ steps.integrations.outputs.name }}")
        self.assertNotIn("harness-integrations", str(with_["repositories"]))
        self.assertEqual(with_.get("permission-actions"), "write")
        # repository_dispatch требует ещё и Contents: write (403 без него).
        self.assertEqual(with_.get("permission-contents"), "write")
        permissions = {k: v for k, v in with_.items() if k.startswith("permission-")}
        self.assertEqual(list(permissions), ["permission-contents", "permission-actions"])

    def test_token_step_is_fail_soft(self) -> None:
        self.assertTrue(self.token.get("continue-on-error"))
        self.assertEqual(self.token["if"], "steps.integrations.outputs.skip != 'true'")

    def test_resolve_applies_default_and_skip_guard(self) -> None:
        env = self.resolve["env"]
        self.assertEqual(
            env["INTEGRATIONS_REPO"],
            "${{ vars.INTEGRATIONS_REPO || 'free-autonomy-harness/harness-integrations' }}",
        )
        self.assertIn('name="${INTEGRATIONS_REPO#*/}"', self.resolve["run"])
        self.assertIn("skip=true", self.resolve["run"])

    def test_core_token_not_extended(self) -> None:
        """Core-токен остаётся scoped на этот репозиторий, не на внешний."""
        self.assertEqual(
            self.core_token["with"]["repositories"],
            "${{ github.event.repository.name }}",
        )

    def test_digest_step_uses_separate_token_and_kicks(self) -> None:
        env = self.digest["env"]
        self.assertEqual(env["GH_TOKEN"], "${{ steps.core-token.outputs.token }}")
        self.assertEqual(
            env["INTEGRATIONS_GH_TOKEN"], "${{ steps.integrations-token.outputs.token }}"
        )
        self.assertIn("INTEGRATIONS_REPO", env)
        self.assertIn("kick_integrations", self.digest["run"])
        self.assertIn('"daily_digest"', self.digest["run"])

    def test_resolve_precedes_token_step(self) -> None:
        ids = [s.get("id") for s in self.steps]
        self.assertLess(ids.index("integrations"), ids.index("integrations-token"))


if __name__ == "__main__":
    unittest.main()
