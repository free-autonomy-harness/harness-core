"""verify_payload для work/agent: манифест-проверки + заявленные профили.

Живой баг lab issue-16 (run 47394058130): агент получил только явные
проверки манифеста и не знал, что core-профиль node-app гоняет unit-тесты
с --coverage, а внешний verifier требует @playwright/test — publish упал
на node-app:unit-coverage до создания PR.

Профили приходят и новым полем `profile:` (static-site|node-app), и
историческим списком `profiles:` (в нём допустим синоним `node-vite`).
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.dispatch import verify_payload  # noqa: E402


class VerifyPayloadTest(unittest.TestCase):
    def test_payload_contains_checks_and_profiles(self) -> None:
        manifest = {
            "verify": [{"name": "readme-exists", "run": "test -s README.md"}],
            "profiles": ["node-vite"],
        }
        payload = json.loads(verify_payload(manifest))
        self.assertEqual(payload["profiles"], ["node-vite"])
        self.assertEqual(payload["checks"][0]["name"], "readme-exists")

    def test_payload_uses_scalar_profile_field(self) -> None:
        manifest = {
            "verify": [{"name": "readme-exists", "run": "test -s README.md"}],
            "profile": "static-site",
        }
        payload = json.loads(verify_payload(manifest))
        self.assertEqual(payload["profiles"], ["static-site"])

    def test_payload_without_optional_keys_is_empty_lists(self) -> None:
        payload = json.loads(verify_payload({"repo": "o/r"}))
        self.assertEqual(payload, {"checks": [], "profiles": []})

    def test_payload_is_valid_json_for_fetch_issue(self) -> None:
        # Контракт с work/scripts/fetch_issue.verify_checks: строки — JSON.
        manifest = {"verify": [{"name": "unit", "run": "npm test"}],
                    "profile": "node-app"}
        self.assertIsInstance(verify_payload(manifest), str)


if __name__ == "__main__":
    unittest.main()
