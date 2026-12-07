"""A4 end-to-end (на фейках): жизненный цикл родителя и его саб-ишью.

Поток, который раньше не был доказан целиком: тестирующий юзер создаёт
задачи как саб-ишью → дети проходят обычный publish → после закрытия
каждого ребёнка `sync_parent_closure` проверяет, все ли дети закрыты, и
закрывает родителя только тогда; новый ребёнок от уже закрытого родителя
переоткрывает его (`ensure_parent_alive`).

Это и есть «авто-merge саб-ишью в общем потоке publish»: никакого
отдельного транспорта у детей нет — они обычные harness:task issue.
"""
from __future__ import annotations

import unittest
from typing import Any

from scripts.subissues import (
    SubissueError,
    ensure_parent_alive,
    parent_is_finished,
    render_task_body,
    sync_parent_closure,
)


class FakeGh:
    """Минимальный GitHub-клиент с issue + sub_issues-линковкой."""

    def __init__(self) -> None:
        self.issues: dict[int, dict[str, Any]] = {}
        self.links: dict[int, list[int]] = {}

    def add_issue(self, number: int, state: str = "open", title: str = "task") -> None:
        self.issues[number] = {"number": number, "state": state, "title": title,
                               "labels": []}

    # --- API, используемое subissues -------------------------------------
    @staticmethod
    def get_issue_state(issue: dict[str, Any]) -> str:
        return str(issue.get("state") or "")

    def get_issue(self, repo: str, number: int) -> dict[str, Any]:
        return self.issues[number]

    def add_sub_issue(self, parent_repo: str, parent_number: int, child_issue_id: int):
        self.links.setdefault(parent_number, []).append(child_issue_id)
        return {"ok": True}

    def list_sub_issues(self, repo: str, number: int):
        return [self.issues[n] for n in self.links.get(number, [])]

    def close_issue(self, repo: str, number: int):
        self.issues[number]["state"] = "closed"
        return self.issues[number]

    def reopen_issue(self, repo: str, number: int):
        self.issues[number]["state"] = "open"
        return self.issues[number]

    def add_label(self, repo: str, number: int, name: str):
        labels = self.issues[number]["labels"]
        if name not in labels:
            labels.append(name)
        return labels

    def remove_label(self, repo: str, number: int, name: str):
        self.issues[number]["labels"] = [
            label for label in self.issues[number]["labels"] if label != name
        ]
        return self.issues[number]["labels"]


class SubissuesFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gh = FakeGh()
        self.gh.add_issue(13, title="[sandbox] Fix production whitescreen")

    def link_child(self, number: int, what: str = "исправить X") -> str:
        body = render_task_body(
            {"what": what, "done_when": "npm test зелёный"},
            parent_repo="o/core", parent_number=13,
        )
        self.gh.add_issue(number, title=what)
        self.gh.add_sub_issue("o/core", 13, number)
        return body

    def test_full_lifecycle(self) -> None:
        # 1. Тест-юзер материализует две задачи как саб-ишью.
        body = self.link_child(20, "пункт 1")
        self.link_child(21, "пункт 2")
        self.assertIn("Родитель: o/core#13", body)
        self.assertIn("- [ ] npm test зелёный", body)

        # 2. Родитель открыт — alive не трогаем.
        alive = ensure_parent_alive(self.gh, "o/core", 13)
        self.assertEqual(alive["action"], "kept_open")
        self.assertEqual(self.gh.issues[13]["state"], "open")

        # 3. Закрылся первый ребёнок (publish merge) — родителю ещё рано.
        self.gh.close_issue("o/core", 20)
        summary = sync_parent_closure(self.gh, "o/core", 13)
        self.assertEqual(summary["action"], "kept_open")
        self.assertEqual(self.gh.issues[13]["state"], "open")

        # 4. Закрылся последний ребёнок — родитель закрывается сам.
        self.gh.close_issue("o/core", 21)
        summary = sync_parent_closure(self.gh, "o/core", 13)
        self.assertEqual(summary["action"], "closed")
        self.assertTrue(summary["parent_closed"])
        self.assertEqual(self.gh.issues[13]["state"], "closed")
        self.assertIn("harness:done", self.gh.issues[13]["labels"])

        # 5. Повторный sync — идемпотентно.
        summary = sync_parent_closure(self.gh, "o/core", 13)
        self.assertEqual(summary["action"], "closed")

        # 6. Тест-юзер нашёл регрессию на живом проекте — новый ребёнок
        # переоткрывает родителя и снимает done.
        self.link_child(22, "регрессия: лента не обновляется")
        alive = ensure_parent_alive(self.gh, "o/core", 13)
        self.assertEqual(alive["action"], "reopened")
        self.assertTrue(alive["reopened"])
        self.assertEqual(self.gh.issues[13]["state"], "open")
        self.assertNotIn("harness:done", self.gh.issues[13]["labels"])

    def test_parent_without_children_is_not_finished(self) -> None:
        self.assertFalse(parent_is_finished([]))
        summary = sync_parent_closure(self.gh, "o/core", 13)
        self.assertEqual(summary["action"], "no_children")
        self.assertEqual(self.gh.issues[13]["state"], "open")

    def test_task_without_done_when_rejected(self) -> None:
        with self.assertRaises(SubissueError):
            render_task_body({"what": "что-то сделать"},
                             parent_repo="o/core", parent_number=13)

    def test_all_children_closed_marks_finished(self) -> None:
        self.link_child(20)
        self.gh.close_issue("o/core", 20)
        self.assertTrue(parent_is_finished(self.gh.list_sub_issues("o/core", 13)))


if __name__ == "__main__":
    unittest.main()
