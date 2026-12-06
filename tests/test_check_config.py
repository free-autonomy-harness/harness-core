"""Регрессия check_config: дубликат YAML-ключа = ошибка, а не молчаливый проигрыш.

Живой баг 2026-12-06: в шаг `core / publish` добавили второй блок `env:`;
PyYAML оставил последний дубликат (check_config зелёный), а GitHub отверг
workflow — каждый push давал startup_failure, dispatch publish не работал
(runs 47669400731…47695347412).
"""
from __future__ import annotations

import unittest

from scripts.check_config import check_workflow_yaml
from scripts.common import HarnessError


class CheckWorkflowYamlTest(unittest.TestCase):
    def test_valid_workflow_passes(self) -> None:
        check_workflow_yaml(
            "name: x\n"
            "on:\n"
            "  workflow_dispatch:\n"
            "jobs:\n"
            "  a:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - env:\n"
            "          A: 1\n"
            "        run: echo ok\n"
        )

    def test_duplicate_step_key_fails(self) -> None:
        with self.assertRaises(HarnessError):
            check_workflow_yaml(
                "jobs:\n"
                "  a:\n"
                "    steps:\n"
                "      - env:\n"
                "          A: 1\n"
                "      - env:\n"
                "          B: 2\n"
                "        env:\n"
                "          C: 3\n"
                "        run: echo\n"
            )

    def test_duplicate_top_level_key_fails(self) -> None:
        with self.assertRaises(HarnessError):
            check_workflow_yaml("name: x\nname: y\n")

    def test_nested_duplicate_fails(self) -> None:
        with self.assertRaises(HarnessError):
            check_workflow_yaml("jobs:\n  a:\n  a:\n")


if __name__ == "__main__":
    unittest.main()
