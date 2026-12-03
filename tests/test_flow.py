from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml

from publish import run as publish_run
from scripts import health, notify
from scripts.common import HarnessError, state_comment
from scripts.dispatch import (
    DEFAULT_WATCHDOG_MINUTES,
    acknowledge_manual_retry,
    apply_comment_command,
    comment_label,
    fail_issue,
)


ROOT = Path(__file__).resolve().parents[1]


def comment_event(
    body: str,
    *,
    login: str = "alice",
    user_type: str = "User",
    association: str = "OWNER",
) -> dict:
    return {
        "issue": {"number": 9},
        "comment": {
            "body": body,
            "author_association": association,
            "user": {"login": login, "type": user_type},
        },
    }


class FlowTest(unittest.TestCase):
    def test_manual_task_retry_clears_failed(self) -> None:
        api = mock.Mock()
        api.issue_comments.return_value = []
        labels = acknowledge_manual_retry(
            api,
            "o/r",
            9,
            ["target:sandbox", "harness:task", "harness:failed"],
        )
        self.assertNotIn("harness:failed", labels)
        api.remove_label.assert_called_once_with("o/r", 9, "harness:failed")
        api.add_labels.assert_not_called()

    def test_issue_comment_commands_are_trusted_and_bot_safe(self) -> None:
        self.assertEqual(comment_label(comment_event("/harness retry")), "harness:task")
        self.assertEqual(
            comment_label(comment_event("/harness continue\nпояснение")),
            "harness:continue",
        )
        self.assertIsNone(comment_label(comment_event("обычный комментарий")))
        self.assertIsNone(comment_label(comment_event("/harness run", association="NONE")))
        self.assertIsNone(comment_label(comment_event("/harness run", user_type="Bot")))
        self.assertIsNone(
            comment_label(comment_event("/harness run", login="free-autonomy-harness-bot[bot]"))
        )
        pr_event = comment_event("/harness run")
        pr_event["issue"]["pull_request"] = {"url": "https://example.invalid"}
        self.assertIsNone(comment_label(pr_event))

    def test_dispatch_failure_leaves_failed_without_queue_label(self) -> None:
        api = mock.Mock()
        api.issue_comments.return_value = []
        fail_issue(api, "o/r", 9, "boom")
        api.add_labels.assert_called_once_with("o/r", 9, ["harness:failed"])
        self.assertEqual(
            [call.args[2] for call in api.remove_label.call_args_list],
            ["harness:active", "harness:task", "harness:continue"],
        )

    def test_comment_retry_removes_failure_before_adding_task(self) -> None:
        api = mock.Mock()
        api.get_issue.return_value = {
            "number": 9,
            "labels": [{"name": "harness:failed"}, {"name": "target:sandbox"}],
        }
        api.issue_comments.return_value = []
        self.assertTrue(apply_comment_command(api, "o/r", comment_event("/harness retry")))
        calls = [
            call
            for call in api.mock_calls
            if call[0] in {"remove_label", "add_labels"}
        ]
        failed_index = calls.index(mock.call.remove_label("o/r", 9, "harness:failed"))
        task_index = calls.index(mock.call.add_labels("o/r", 9, ["harness:task"]))
        self.assertLess(failed_index, task_index)

    def test_early_continue_event_cannot_pass_active_guard(self) -> None:
        api = mock.Mock()
        publish_run.transition_to_continue(api, "o/r", 9)
        calls = [
            call
            for call in api.mock_calls
            if call[0] in {"remove_label", "add_labels"}
        ]
        # Queue-label виден до cleanup: ранний labeled-dispatch увидит active и
        # выйдет. После state/progress его заменяет explicit wake-up ниже.
        self.assertEqual(calls[0], mock.call.add_labels("o/r", 9, ["harness:continue"]))
        self.assertLess(
            calls.index(mock.call.add_labels("o/r", 9, ["harness:continue"])),
            calls.index(mock.call.remove_label("o/r", 9, "harness:active")),
        )

    def test_next_iteration_has_explicit_dispatch_wakeup(self) -> None:
        api = mock.Mock()
        api.default_branch.return_value = "main"
        publish_run.dispatch_next_iteration(api, "o/r", 9, 2)
        api.dispatch_workflow.assert_called_once_with("o/r", "dispatch.yml", "main", {})

    def test_watchdog_default_exceeds_model_worst_case(self) -> None:
        # Calls: 120+90+60+60+60=390 мин; preflight: 5*5=25 мин.
        self.assertEqual(DEFAULT_WATCHDOG_MINUTES, 450)
        self.assertGreater(DEFAULT_WATCHDOG_MINUTES, 415)

    def test_health_reports_failed_without_key_error(self) -> None:
        api = mock.Mock()
        api.get_variable.side_effect = lambda repo, name: {
            "HARNESS_PAUSED": "false",
            "HARNESS_FAILURES": "0",
            "HARNESS_DRY_RUN": "false",
        }[name]
        api.list_issues.side_effect = lambda repo, labels: (
            [{"number": 9}] if labels == "harness:failed" else []
        )
        api.issue_comments.return_value = [
            {
                "user": {"login": "free-autonomy-harness-bot[bot]"},
                "body": state_comment({"iteration": 2, "finished": False, "plan": ["step"]}),
            }
        ]
        output = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}, clear=True),
            mock.patch.object(health, "GitHub", return_value=api),
            redirect_stdout(output),
        ):
            self.assertEqual(health.main(), 0)
        self.assertIn("failed: 1 #9", output.getvalue())
        self.assertIn("issue #9: iteration 2", output.getvalue())

    def test_missing_artifact_meta_uses_failed_transition(self) -> None:
        core = mock.Mock()
        target = mock.Mock()
        core.get_issue.return_value = {
            "number": 9,
            "title": "[sandbox] test",
            "labels": [{"name": "harness:active"}],
        }
        core.get_variable.return_value = "0"
        core.issue_comments.return_value = []
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(
                artifact_dir=tmp,
                target="sandbox",
                issue=9,
                run_id="123",
            )
            env = {
                "ISSUE_REPO": "o/core",
                "TARGET_REPO": "free-autonomy-harness/harness-sandbox",
                "TARGET_TOKEN": "target-token",
                "CORE_TOKEN": "core-token",
            }
            with (
                mock.patch.dict(os.environ, env, clear=True),
                mock.patch.object(publish_run, "GitHub", side_effect=[core, target]),
            ):
                self.assertEqual(publish_run.publish(args), 1)
        core.add_labels.assert_any_call("o/core", 9, ["harness:failed"])
        core.remove_label.assert_any_call("o/core", 9, "harness:active")

    def test_unfinished_publish_dispatches_after_complete_transition(self) -> None:
        core = mock.Mock()
        target = mock.Mock()
        core.default_branch.return_value = "main"
        core.get_issue.return_value = {
            "number": 9,
            "title": "[sandbox] test",
            "labels": [{"name": "harness:active"}, {"name": "target:sandbox"}],
        }
        events: list[tuple[str, str]] = []
        core.remove_label.side_effect = lambda repo, issue, label: events.append(("remove", label))
        core.add_labels.side_effect = lambda repo, issue, labels: events.append(("add", labels[0]))
        core.dispatch_workflow.side_effect = lambda *args: events.append(("dispatch", args[1]))
        args = SimpleNamespace(
            artifact_dir="artifact", target="sandbox", issue=9, run_id="123"
        )
        env = {
            "ISSUE_REPO": "o/core",
            "TARGET_REPO": "free-autonomy-harness/harness-sandbox",
            "TARGET_TOKEN": "target-token",
            "CORE_TOKEN": "core-token",
        }
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(publish_run, "GitHub", side_effect=[core, target]),
            mock.patch.object(
                publish_run,
                "load_meta",
                return_value={"base_sha": "a" * 40, "route": "test"},
            ),
            mock.patch.object(publish_run, "validate_meta"),
            mock.patch.object(publish_run, "load_patch", return_value=Path("patch.diff")),
            mock.patch.object(publish_run, "clone_target"),
            mock.patch.object(publish_run, "apply_patch"),
            mock.patch.object(
                publish_run,
                "take_state",
                return_value={"iteration": 1, "finished": False, "plan": ["next"]},
            ),
            mock.patch.object(publish_run, "has_staged_changes", return_value=False),
            mock.patch.object(publish_run, "verify_in_copy", return_value={"ok": True, "checks": []}),
            mock.patch.object(
                publish_run,
                "post_state",
                side_effect=lambda *args, **kwargs: events.append(("state", "saved")),
            ),
            mock.patch.object(
                publish_run,
                "upsert_progress",
                side_effect=lambda *args, **kwargs: events.append(("progress", "saved")),
            ),
        ):
            self.assertEqual(publish_run.publish(args), 0)
        names = [name for name, value in events]
        # Ранний add continue намеренно допускает race с active guard. Гарантия —
        # финальный wake-up только после ПОСЛЕДНЕЙ label mutation и state/progress.
        last_label_index = max(
            index for index, name in enumerate(names) if name in {"add", "remove"}
        )
        state_index = names.index("state", last_label_index)
        progress_index = names.index("progress", state_index)
        dispatch_index = names.index("dispatch", progress_index)
        self.assertLess(last_label_index, state_index)
        self.assertLess(state_index, progress_index)
        self.assertLess(progress_index, dispatch_index)
        self.assertIn(("remove", "harness:active"), events)
        self.assertIn(("add", "harness:continue"), events)

    def test_state_only_final_without_pr_closes_issue(self) -> None:
        core = mock.Mock()
        target = mock.Mock()
        core.get_issue.return_value = {
            "number": 9,
            "title": "[sandbox] test",
            "labels": [{"name": "harness:active"}, {"name": "target:sandbox"}],
        }
        args = SimpleNamespace(
            artifact_dir="artifact", target="sandbox", issue=9, run_id="123"
        )
        env = {
            "ISSUE_REPO": "o/core",
            "TARGET_REPO": "free-autonomy-harness/harness-sandbox",
            "TARGET_TOKEN": "target-token",
            "CORE_TOKEN": "core-token",
        }
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(publish_run, "GitHub", side_effect=[core, target]),
            mock.patch.object(
                publish_run,
                "load_meta",
                return_value={"base_sha": "a" * 40, "route": "test"},
            ),
            mock.patch.object(publish_run, "validate_meta"),
            mock.patch.object(publish_run, "load_patch", return_value=Path("patch.diff")),
            mock.patch.object(publish_run, "clone_target"),
            mock.patch.object(publish_run, "apply_patch"),
            mock.patch.object(
                publish_run,
                "take_state",
                return_value={"iteration": 1, "finished": True, "plan": []},
            ),
            mock.patch.object(publish_run, "has_staged_changes", return_value=False),
            mock.patch.object(publish_run, "verify_in_copy", return_value={"ok": True, "checks": []}),
            mock.patch.object(publish_run, "find_open_pr", return_value=None),
            mock.patch.object(publish_run, "post_state"),
            mock.patch.object(publish_run, "upsert_progress"),
        ):
            self.assertEqual(publish_run.publish(args), 0)
        core.add_labels.assert_any_call("o/core", 9, ["harness:done"])
        core.close_issue.assert_called_once_with("o/core", 9)

    def test_state_only_final_with_open_pr_verifies_pr_head(self) -> None:
        """Финальная итерация без правок обязана тестировать накопленный PR."""
        core = mock.Mock()
        target = mock.Mock()
        core.get_issue.return_value = {
            "number": 9,
            "title": "[sandbox] test",
            "labels": [{"name": "harness:continue"}, {"name": "target:sandbox"}],
        }
        pr = {"number": 10, "head": {"sha": "b" * 40}}
        args = SimpleNamespace(
            artifact_dir="artifact", target="sandbox", issue=9, run_id="123"
        )
        env = {
            "ISSUE_REPO": "o/core",
            "TARGET_REPO": "free-autonomy-harness/harness-sandbox",
            "TARGET_TOKEN": "target-token",
            "CORE_TOKEN": "core-token",
        }
        verify_results = iter([
            {"ok": True, "checks": []},  # холостой прогон на base
            {"ok": True, "checks": [{"name": "unit-tests", "ok": True}]},  # на PR head
        ])
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(publish_run, "GitHub", side_effect=[core, target]),
            mock.patch.object(
                publish_run,
                "load_meta",
                return_value={"base_sha": "a" * 40, "route": "test"},
            ),
            mock.patch.object(publish_run, "validate_meta"),
            mock.patch.object(publish_run, "load_patch", return_value=Path("patch.diff")),
            mock.patch.object(publish_run, "clone_target"),
            mock.patch.object(publish_run, "apply_patch"),
            mock.patch.object(
                publish_run,
                "take_state",
                return_value={"iteration": 2, "finished": True, "plan": []},
            ),
            mock.patch.object(publish_run, "has_staged_changes", return_value=False),
            mock.patch.object(publish_run, "verify_in_copy", side_effect=lambda d, m: next(verify_results)) as verify_mock,
            mock.patch.object(publish_run, "find_open_pr", return_value=pr),
            mock.patch.object(publish_run, "checkout_ref", return_value="b" * 40) as co,
            mock.patch.object(publish_run, "wait_for_checks"),
            mock.patch.object(publish_run, "merge_pr"),
            mock.patch.object(publish_run, "post_merge_verify"),
            mock.patch.object(publish_run, "run_deployment_gate"),
            mock.patch.object(publish_run, "close_pr"),
            mock.patch.object(publish_run, "post_state"),
            mock.patch.object(publish_run, "upsert_progress"),
        ):
            publish_run.publish(args)
        # PR head был подтянут и финальный verify гонялся на нём.
        co.assert_called_once()
        self.assertEqual(co.call_args[0][1], "b" * 40)
        self.assertEqual(verify_mock.call_count, 2)

    def test_state_only_final_fails_when_pr_head_verify_fails(self) -> None:
        core = mock.Mock()
        target = mock.Mock()
        core.get_issue.return_value = {
            "number": 9,
            "title": "[sandbox] test",
            "labels": [{"name": "harness:continue"}, {"name": "target:sandbox"}],
        }
        pr = {"number": 10, "head": {"sha": "b" * 40}}
        args = SimpleNamespace(
            artifact_dir="artifact", target="sandbox", issue=9, run_id="123"
        )
        env = {
            "ISSUE_REPO": "o/core",
            "TARGET_REPO": "free-autonomy-harness/harness-sandbox",
            "TARGET_TOKEN": "target-token",
            "CORE_TOKEN": "core-token",
        }
        verify_results = iter([
            {"ok": True, "checks": []},
            {"ok": False, "checks": [{"name": "unit-tests", "ok": False,
                                      "exit_code": 1, "stderr": "2 tests failed"}]},
        ])
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(publish_run, "GitHub", side_effect=[core, target]),
            mock.patch.object(
                publish_run,
                "load_meta",
                return_value={"base_sha": "a" * 40, "route": "test"},
            ),
            mock.patch.object(publish_run, "validate_meta"),
            mock.patch.object(publish_run, "load_patch", return_value=Path("patch.diff")),
            mock.patch.object(publish_run, "clone_target"),
            mock.patch.object(publish_run, "apply_patch"),
            mock.patch.object(
                publish_run,
                "take_state",
                return_value={"iteration": 2, "finished": True, "plan": []},
            ),
            mock.patch.object(publish_run, "has_staged_changes", return_value=False),
            mock.patch.object(publish_run, "verify_in_copy", side_effect=lambda d, m: next(verify_results)) as verify_mock,
            mock.patch.object(publish_run, "find_open_pr", return_value=pr),
            mock.patch.object(publish_run, "checkout_ref", return_value="b" * 40) as co,
            mock.patch.object(publish_run, "post_state"),
            mock.patch.object(publish_run, "upsert_progress"),
            mock.patch.object(publish_run, "record_failure") as record_failure,
        ):
            publish_run.publish(args)
        # Merge не случился: финальные тесты красные -> failure.
        self.assertEqual(co.call_count, 1)
        self.assertEqual(verify_mock.call_count, 2)
        record_failure.assert_called_once()

    def test_notify_dispatch_failure_is_visible_and_terminal(self) -> None:
        api = mock.Mock()
        api.default_branch.return_value = "main"
        api.dispatch_workflow.side_effect = HarnessError("boom")
        api.issue_comments.return_value = []
        with mock.patch.object(notify, "GitHub", return_value=api):
            result = notify.main(
                [
                    "--repo", "o/r",
                    "--target", "sandbox",
                    "--issue", "9",
                    "--run-id", "123",
                    "--work-repo", "o/work",
                ]
            )
        self.assertEqual(result, 1)
        api.add_labels.assert_called_once_with("o/r", 9, ["harness:failed"])

    def test_workflow_does_not_react_to_summary_edits_or_bot_comments(self) -> None:
        path = ROOT / ".github" / "workflows" / "dispatch.yml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        triggers = data.get("on") or data.get(True)
        self.assertEqual(triggers["issues"]["types"], ["labeled"])
        self.assertEqual(triggers["issue_comment"]["types"], ["created"])
        condition = data["jobs"]["dispatch"]["if"]
        self.assertIn("github.event.comment.user.type != 'Bot'", condition)
        self.assertIn("github.event.sender.type != 'Bot'", condition)
        self.assertIn("github.event.comment.user.login != 'free-autonomy-harness-bot[bot]'", condition)


if __name__ == "__main__":
    unittest.main()
