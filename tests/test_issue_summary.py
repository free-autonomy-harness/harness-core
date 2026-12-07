"""Регрессия upsert_issue_summary: незакрытый блок не оставляет висячий START.

Сценарий (ревью MiniMax, 2026-12-07): прошлый прогон упал между записью
`<!-- harness-summary v1 -->` и закрывающим маркером; следующий upsert
дописывал второй блок, а читатели тела (work/fetch_issue, ab_report)
вырезают от START до конца — оригинальная задача выживала, но в теле
навсегда оставался мусор и второй блок.
"""
from __future__ import annotations

import unittest
from typing import Any

from scripts.common import (
    SUMMARY_END,
    SUMMARY_START,
    upsert_issue_summary,
)


class FakeApi:
    def __init__(self, body: str) -> None:
        self.body = body
        self.updates: list[str] = []

    def get_issue(self, repo: str, issue: int) -> dict[str, Any]:
        return {"body": self.body}

    def update_issue(self, repo: str, issue: int, *, body: str) -> None:
        self.updates.append(body)


class UpsertIssueSummaryTest(unittest.TestCase):
    def test_replaces_closed_block(self) -> None:
        task = "## Задача\n\nСделай фичу.\n"
        api = FakeApi(task + SUMMARY_START + "\nстарая сводка\n" + SUMMARY_END + "\n")
        upsert_issue_summary(api, "o/core", 1, {"iteration": 3, "finished": True})
        body = api.updates[0]
        self.assertIn("Сделай фичу.", body)
        self.assertEqual(body.count(SUMMARY_START), 1)
        self.assertEqual(body.count(SUMMARY_END), 1)
        self.assertNotIn("старая сводка", body)

    def test_unclosed_block_tail_is_replaced_not_duplicated(self) -> None:
        task = "## Задача\n\nСделай фичу.\n"
        api = FakeApi(task + SUMMARY_START + "\n- Продолжение: **2**\nобрыв прогона")
        upsert_issue_summary(api, "o/core", 1, {"iteration": 3, "finished": True})
        body = api.updates[0]
        self.assertIn("Сделай фичу.", body)
        self.assertEqual(body.count(SUMMARY_START), 1, "висячий START должен исчезнуть")
        self.assertEqual(body.count(SUMMARY_END), 1)
        self.assertNotIn("обрыв прогона", body)

    def test_appends_block_to_clean_body(self) -> None:
        api = FakeApi("## Задача\n\nСделай фичу.\n")
        upsert_issue_summary(api, "o/core", 1, {"iteration": 1})
        body = api.updates[0]
        self.assertTrue(body.startswith("## Задача"))
        self.assertEqual(body.count(SUMMARY_START), 1)


if __name__ == "__main__":
    unittest.main()
