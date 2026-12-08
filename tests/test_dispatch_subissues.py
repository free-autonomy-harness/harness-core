"""P4.8: саб-ишью тест-юзера продвигаются в task немедленно (не ждут daily).

Маркер — строка ``Родитель: owner/repo#N`` в теле ишью (пишет
``work/scripts/test_user.py:task_body``). Остальной backlog (новые идеи)
остаётся на дневном капе. Выбор задачи — по created_at (старейшая первой).
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import dispatch  # noqa: E402


def issue(number: int, body: str = "") -> dict:
    return {"number": number, "title": f"task {number}", "body": body}


class PromoteSubissuesTest(unittest.TestCase):
    def test_promotes_only_marked_subissues(self) -> None:
        api = mock.MagicMock()
        api.list_issues.return_value = [
            issue(27, "Сделать X\n\nРодитель: free-autonomy-harness/harness-core#25\n\n"),
            issue(36, "Просто идея без родителя"),
            issue(38, "Родитель: free-autonomy-harness/harness-core#16"),
        ]
        promoted = dispatch.promote_subissues(api, "o/core")
        self.assertEqual(promoted, [27, 38])
        api.post.assert_any_call(
            "/repos/o/core/issues/27/labels", {"labels": ["harness:task"]}
        )
        api.post.assert_any_call(
            "/repos/o/core/issues/38/labels", {"labels": ["harness:task"]}
        )
        self.assertEqual(api.post.call_count, 2)

    def test_no_subissues_no_promotions(self) -> None:
        api = mock.MagicMock()
        api.list_issues.return_value = [issue(36, "Просто идея")]
        promoted = dispatch.promote_subissues(api, "o/core")
        self.assertEqual(promoted, [])
        api.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
