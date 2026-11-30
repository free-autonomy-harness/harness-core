#!/usr/bin/env python3
"""core / health: сводка состояния харнеса для Actions summary и логов."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import GitHub, env, parse_state_comment  # noqa: E402


def main() -> int:
    repo = env("GITHUB_REPOSITORY", required=True)
    api = GitHub()

    paused = (api.get_variable(repo, "HARNESS_PAUSED") or "").lower() in {"1", "true", "yes", "on"}
    failures = api.get_variable(repo, "HARNESS_FAILURES") or "0"
    dry_run = (api.get_variable(repo, "HARNESS_DRY_RUN") or "").lower() in {"1", "true", "yes", "on"}

    labels = {
        "blocked": api.list_issues(repo, labels="harness:blocked"),
        "active": api.list_issues(repo, labels="harness:active"),
        "continue": api.list_issues(repo, labels="harness:continue"),
        "task": api.list_issues(repo, labels="harness:task"),
    }

    lines = [
        "# Harness health",
        f"- paused: **{paused}**",
        f"- failures: {failures}",
        f"- dry-run: {dry_run}",
    ]
    for name, issues in labels.items():
        lines.append(f"- {name}: {len(issues)} " + ", ".join(f"#{i['number']}" for i in issues))

    for issue in labels["continue"]:
        state = None
        for comment in reversed(api.issue_comments(repo, int(issue["number"]))):
            parsed = parse_state_comment(str(comment.get("body") or ""))
            if parsed:
                state = parsed
                break
        if state:
            lines.append(
                f"- issue #{issue['number']}: iteration {state.get('iteration')}, "
                f"finished={state.get('finished')}, next={str(state.get('next') or '')[:120]}"
            )

    if paused or labels["blocked"]:
        lines.insert(1, "## ALERT: harness остановлен или есть заблокированные задачи")

    print("\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
