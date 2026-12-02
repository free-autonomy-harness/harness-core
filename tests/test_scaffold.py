from __future__ import annotations

import base64
import json
import unittest

from deploy.scaffold import (
    MANAGED_MARKER,
    WORKFLOW_PATH,
    build_commands,
    plan_scaffold,
    render_workflow,
    scaffold_target,
)
from scripts.common import GitHubError, HarnessError

PACKAGE = {
    "scripts": {
        "typecheck": "tsc --noEmit",
        "test:coverage": "vitest run --coverage",
        "build": "tsc --noEmit && vite build",
    }
}


class FakeAPI:
    """Минимальный contents-API: файлы в словаре, sha считаем сами."""

    def __init__(self, files: dict[str, str] | None = None) -> None:
        self.files = dict(files or {})
        self.puts: list[tuple[str, dict]] = []

    def get(self, path: str) -> object:
        prefix = "/repos/o/harness-sandbox/contents/"
        if not path.startswith(prefix):
            raise AssertionError(f"unexpected path {path}")
        name = path[len(prefix):]
        if name not in self.files:
            raise GitHubError(404, "Not Found", path)
        return {
            "content": base64.b64encode(self.files[name].encode("utf-8")).decode("ascii"),
            "sha": f"sha-{name}",
        }

    def put(self, path: str, data: dict) -> None:
        self.puts.append((path, data))


def manifest(**deployment) -> dict:
    base = {
        "kind": "github-pages",
        "url": "https://o.github.io/harness-sandbox/",
        "workflow_names": ["Deploy to GitHub Pages"],
    }
    base.update(deployment)
    return {
        "alias": "sandbox",
        "repo": "o/harness-sandbox",
        "branch": "main",
        "deployment": base,
    }


def files() -> dict[str, str]:
    return {
        "package.json": json.dumps(PACKAGE),
        "package-lock.json": "{}",
    }


class BuildCommandsTest(unittest.TestCase):
    def test_commands_follow_package_scripts(self) -> None:
        self.assertEqual(
            build_commands(PACKAGE),
            [
                "npm ci --no-audit --no-fund",
                "npm run typecheck",
                "npm run test:coverage",
                "npm run build",
            ],
        )

    def test_plain_test_script_is_accepted(self) -> None:
        package = {"scripts": {"type-check": "tsc", "test": "vitest run", "build": "vite build"}}
        self.assertEqual(
            build_commands(package),
            [
                "npm ci --no-audit --no-fund",
                "npm run type-check",
                "npm run test",
                "npm run build",
            ],
        )

    def test_missing_scripts_fail_closed(self) -> None:
        for missing in ("typecheck", "test:coverage", "build"):
            package = json.loads(json.dumps(PACKAGE))
            package["scripts"].pop(missing, None)
            with self.assertRaises(HarnessError):
                build_commands(package)

    def test_plain_test_only_is_not_enough_without_coverage(self) -> None:
        package = {"scripts": {"typecheck": "tsc", "build": "vite build"}}
        with self.assertRaises(HarnessError):
            build_commands(package)


class RenderTest(unittest.TestCase):
    def test_template_is_marked_and_checks_bundle(self) -> None:
        text = render_workflow(commands=build_commands(PACKAGE))
        self.assertIn(MANAGED_MARKER, text)
        self.assertIn("name: Deploy to GitHub Pages", text)
        self.assertIn("run: npm run build", text)
        self.assertIn("branches: [main]", text)
        self.assertIn("/src/main.tsx", text)
        self.assertIn("actions/deploy-pages@v4", text)
        self.assertIn("actions/upload-pages-artifact@v3", text)

    def test_custom_names_are_applied(self) -> None:
        text = render_workflow(
            name="Deploy site",
            branch="prod",
            commands=["npm ci"],
            artifact_dir="public",
            node_version="20",
        )
        self.assertIn("name: Deploy site", text)
        self.assertIn("branches: [prod]", text)
        self.assertIn("public/index.html", text)
        self.assertIn('node-version: "20"', text)

    def test_base_path_check_is_present_when_configured(self) -> None:
        text = render_workflow(commands=["npm ci"], base_path="/harness-sandbox/")
        self.assertIn("does not use the Pages base path /harness-sandbox/", text)
        self.assertIn('grep -q "/harness-sandbox/" dist/index.html', text)

    def test_base_path_check_is_skipped_for_root_sites(self) -> None:
        text = render_workflow(commands=["npm ci"], base_path="/")
        self.assertNotIn("does not use the Pages base path", text)


class PlanTest(unittest.TestCase):
    def test_create_when_missing(self) -> None:
        api = FakeAPI(files())
        self.assertEqual(plan_scaffold(api, "o/harness-sandbox", "x")["action"], "create")

    def test_unchanged_when_equal(self) -> None:
        api = FakeAPI(files())
        api.files[WORKFLOW_PATH] = "content\n"
        self.assertEqual(plan_scaffold(api, "o/harness-sandbox", "content\n")["action"], "unchanged")

    def test_update_when_managed(self) -> None:
        api = FakeAPI(files())
        api.files[WORKFLOW_PATH] = f"# {MANAGED_MARKER}\nold\n"
        self.assertEqual(plan_scaffold(api, "o/harness-sandbox", "new\n")["action"], "update")

    def test_conflict_when_foreign(self) -> None:
        api = FakeAPI(files())
        api.files[WORKFLOW_PATH] = "name: чужой workflow\n"
        self.assertEqual(plan_scaffold(api, "o/harness-sandbox", "new\n")["action"], "conflict")


class ScaffoldTargetTest(unittest.TestCase):
    def test_creates_workflow_in_target(self) -> None:
        api = FakeAPI(files())
        result = scaffold_target(api, "sandbox", manifest())
        self.assertEqual(result["action"], "create")
        path, payload = api.puts[0]
        self.assertEqual(path, f"/repos/o/harness-sandbox/contents/{WORKFLOW_PATH}")
        self.assertEqual(payload["branch"], "main")
        content = base64.b64decode(payload["content"]).decode("utf-8")
        self.assertIn(MANAGED_MARKER, content)
        self.assertIn("name: Deploy to GitHub Pages", content)

    def test_dry_run_writes_nothing(self) -> None:
        api = FakeAPI(files())
        result = scaffold_target(api, "sandbox", manifest(), dry_run=True)
        self.assertEqual(result["action"], "create")
        self.assertTrue(result["dry_run"])
        self.assertEqual(api.puts, [])

    def test_foreign_workflow_is_not_overwritten(self) -> None:
        data = files()
        data[WORKFLOW_PATH] = "name: чужой\n"
        api = FakeAPI(data)
        with self.assertRaisesRegex(HarnessError, "not harness-managed"):
            scaffold_target(api, "sandbox", manifest())
        self.assertEqual(api.puts, [])

    def test_missing_lockfile_stops(self) -> None:
        api = FakeAPI({"package.json": json.dumps(PACKAGE)})
        with self.assertRaisesRegex(HarnessError, "package-lock.json"):
            scaffold_target(api, "sandbox", manifest())

    def test_target_without_deployment_is_refused(self) -> None:
        api = FakeAPI(files())
        with self.assertRaisesRegex(HarnessError, "no deployment section"):
            scaffold_target(api, "sandbox", {"alias": "sandbox", "repo": "o/harness-sandbox"})

    def test_base_path_defaults_to_repo_name(self) -> None:
        api = FakeAPI(files())
        result = scaffold_target(api, "sandbox", manifest())
        self.assertEqual(result["base_path"], "/harness-sandbox/")
        content = base64.b64decode(api.puts[0][1]["content"]).decode("utf-8")
        self.assertIn("does not use the Pages base path /harness-sandbox/", content)


if __name__ == "__main__":
    unittest.main()
