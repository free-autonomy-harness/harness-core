#!/usr/bin/env python3
"""Resume: снять HARNESS_PAUSED/dry-run, сбросить failures, вернуть blocked -> task."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import (  # noqa: E402
    GitHub,
    HarnessError,
    env,
    issue_labels,
    parse_state_comment,
    truthy,
)


def main() -> int:
    repo = env("GITHUB_REPOSITORY", required=True)
    api = GitHub()
    api.set_variable(repo, "HARNESS_PAUSED", "false")
    api.set_variable(repo, "HARNESS_FAILURES", "0")
    # Возвращаем полностью автономный цикл: без ручного merge после publish.
    api.set_variable(repo, "HARNESS_DRY_RUN", "false")
    print("[resume] pause=false failures=0 dry_run=false")

    # И failed, и blocked возвращаются в очередь: state/plan из issue говорит,
    # продолжать итерацию (harness:continue) или начать задачу заново.
    targets: dict[int, dict] = {}
    for label_name in ("harness:blocked", "harness:failed"):
        for issue in api.list_issues(repo, labels=label_name):
            targets[int(issue["number"])] = issue
    for number, issue in sorted(targets.items()):
        labels = issue_labels(issue)
        api.remove_label(repo, number, "harness:blocked")
        api.remove_label(repo, number, "harness:failed")

        state = None
        for comment in reversed(api.issue_comments(repo, number)):
            parsed = parse_state_comment(str(comment.get("body") or ""))
            if parsed:
                state = parsed
                break
        resume_label = (
            "harness:continue"
            if state and not truthy(str(state.get("finished")))
            else "harness:task"
        )
        api.add_labels(repo, number, [resume_label])
        api.comment(
            repo,
            number,
            f"`core / resume`: блокировка снята, задача возвращена в очередь (`{resume_label}`).",
        )
        print(f"[resume] unblocked #{number}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
