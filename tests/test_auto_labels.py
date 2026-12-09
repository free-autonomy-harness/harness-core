"""Авто-выдача лейблов по телу задачи (решение владельца 2026-12-09).

Тело issue пишет доверенный автор — явное упоминание dependency-файлов
это и есть разрешение allow-deps, publish/dispatch выдают его сами.
allow-tests НЕ выдаётся автоматически (анти-чит гейт).
"""
from __future__ import annotations

import unittest

from scripts.common import auto_grant_labels


class AutoGrantLabelsTest(unittest.TestCase):
    def test_explicit_package_json_grants_allow_deps(self) -> None:
        body = "Добавь в package.json npm-скрипт publish:telegram."
        self.assertEqual(auto_grant_labels(body, set()), ["allow-deps"])

    def test_russian_dependency_word_grants(self) -> None:
        body = "Скрипт должен работать без внешних зависимостей."
        self.assertEqual(auto_grant_labels(body, set()), ["allow-deps"])

    def test_lockfile_and_other_ecosystems_grant(self) -> None:
        for marker in ("package-lock.json", "lockfile", "requirements.txt", "pyproject.toml", "go.mod"):
            with self.subTest(marker=marker):
                self.assertEqual(auto_grant_labels(f"Обнови {marker}.", set()), ["allow-deps"])

    def test_no_markers_no_grant(self) -> None:
        self.assertEqual(auto_grant_labels("Поправь README и стили на странице.", set()), [])

    def test_empty_body_no_grant(self) -> None:
        self.assertEqual(auto_grant_labels("", set()), [])

    def test_existing_allow_deps_not_duplicated(self) -> None:
        body = "Обнови package.json."
        self.assertEqual(auto_grant_labels(body, {"allow-deps"}), [])

    def test_allow_tests_never_auto_granted(self) -> None:
        # Анти-чит гейт: ослабление защищённых тестов разрешает только оператор.
        body = "Напиши тесты и обнови package.json."
        self.assertEqual(auto_grant_labels(body, set()), ["allow-deps"])


if __name__ == "__main__":
    unittest.main()
