"""Очередь самоподдерживающаяся: publish пинает `core / dispatch` всегда.

Живой факт 2026-12-07: cron GitHub откладывается на часы (последние
schedule-запуски: 00:32, 08:59 при */15), а fain#25 ждал >1 часа после
закрытия sandbox#24. Теперь финальный шаг publish (`if: always()`)
dispatch'ит `core / dispatch` — следующая задача берётся немедленно.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish.yml"


class PublishQueueKickTest(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = yaml.safe_load(WF.read_text(encoding="utf-8"))
        self.steps = self.doc["jobs"]["publish"]["steps"]

    def test_final_step_kicks_dispatch_always(self) -> None:
        kick = next(
            (s for s in self.steps if (s.get("name") or "").startswith("Kick next queue task")),
            None,
        )
        self.assertIsNotNone(kick, "финальный шаг очереди отсутствует")
        self.assertEqual(kick["if"], "always()")
        self.assertIn("dispatch.yml", kick["run"])
        # inputs идут через env, не интерполяцией в run (CV103).
        self.assertNotIn("${{ inputs.", kick["run"])

    def test_kick_uses_core_token_scoped_to_this_repo(self) -> None:
        kick = next(
            s for s in self.steps if (s.get("name") or "").startswith("Kick next queue task")
        )
        env = kick["env"]
        self.assertEqual(env["GH_TOKEN"], "${{ steps.core-token.outputs.token }}")
        self.assertEqual(env["CORE_REPO"], "${{ github.repository }}")


if __name__ == "__main__":
    unittest.main()
