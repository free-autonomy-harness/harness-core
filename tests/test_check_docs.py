"""Регрессия check_docs: относительные ссылки в *.md и нумерация CVxx.

Живой баг 2026-12-08: в docs/plan/WORKSPACE.md было 10 битых относительных
ссылок — рассчитывались от корня репо, а файл лежит в ``docs/plan/`` (на
GitHub 404). Этот модуль фиксирует контракт: ссылка резолвится относительно
файла-источника, якоря и внешние http(s) не проверяются, нумерация CVxx в
``docs/CAPABILITIES.md`` непрерывна с CV01.

Все фикстуры — во временных каталогах; реальные файлы репозитория не трогаем.
"""
from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from scripts.check_docs import check, extract_links, is_external, main


def capabilities_table(numbers: list[int]) -> str:
    rows = ["# Реестр возможностей", "", "| ID | Что | Где | Статус |", "|---|---|---|---|"]
    for n in numbers:
        rows.append(f"| CV{n:02d} | возможность {n} | файл | OK |")
    return "\n".join(rows) + "\n"


class Fixture:
    """Временный «репозиторий»: docs/CAPABILITIES.md + произвольные файлы."""

    def __init__(self, tmp: Path, files: dict[str, str], cv: list[int] | None = (1, 2)) -> None:
        self.root = tmp
        all_files = dict(files)
        if cv is not None:
            all_files.setdefault("docs/CAPABILITIES.md", capabilities_table(cv))
        for rel, content in all_files.items():
            path = tmp / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")


def make_root(tmp: Path, files: dict[str, str], cv: list[int] | None = (1, 2)) -> Path:
    return Fixture(tmp, files, cv).root


class LinksTest(unittest.TestCase):
    def test_relative_links_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "[plan](docs/plan/WORKSPACE.md)\n",
                    "docs/plan/WORKSPACE.md": "[верх](../../README.md)\n",
                    "docs/plan/sibling.md": "sibling content\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_link_resolves_relative_to_source_file(self) -> None:
        # Регрессия WORKSPACE.md: ссылка из docs/plan/ на docs/bootstrap.md.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "docs/plan/WORKSPACE.md": "[boot](../bootstrap.md)\n",
                    "docs/bootstrap.md": "# Bootstrap\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_broken_link_reported_with_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"docs/plan/WORKSPACE.md": "строка 1\n[boot](../bootstrap.md)\n"},
            )
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("docs/plan/WORKSPACE.md:2:", problems[0])
            self.assertIn("../bootstrap.md", problems[0])

    def test_root_markdown_is_scanned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[нет](missing.md)\n"})
            self.assertEqual(len(check(root)), 1)

    def test_anchor_only_link_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[якорь](#раздел)\n"})
            self.assertEqual(check(root), [])

    def test_fragment_checked_against_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "a.md": "[ok](b.md#секция)\n[bad](missing.md#секция)\n",
                    "b.md": "# b\n",
                },
            )
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("missing.md#секция", problems[0])

    def test_external_links_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": (
                        "[https](https://example.com/no/such/file.md)\n"
                        "[http](http://example.com/x)\n"
                        "[mailto](mailto:a@b.c)\n"
                        "[protocol-relative](//example.com/x.md)\n"
                        "[ftp](ftp://example.com/x.md)\n"
                    )
                },
            )
            self.assertEqual(check(root), [])

    def test_angle_bracket_destination_with_spaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {
                    "README.md": "[doc](<my file.md>)\n",
                    "my file.md": "# spaced\n",
                },
            )
            self.assertEqual(check(root), [])

    def test_image_link_checked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"README.md": "![img](img/missing.png)\n![ok](img/ok.png)\n", "img/ok.png": "png"},
            )
            problems = check(root)
            self.assertEqual(len(problems), 1)
            self.assertIn("img/missing.png", problems[0])

    def test_hidden_dirs_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {".git/hooks/notes.md": "[нет](nope.md)\n", "README.md": "ок\n"},
            )
            self.assertEqual(check(root), [])


class CapabilitiesTest(unittest.TestCase):
    def test_continuous_numbering_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=list(range(1, 6)))
            self.assertEqual(check(root), [])

    def test_gap_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[1, 2, 4])
            problems = check(root)
            self.assertTrue(any("CV03" in p for p in problems), problems)

    def test_must_start_at_cv01(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[2, 3])
            problems = check(root)
            self.assertTrue(any("CV01" in p for p in problems), problems)

    def test_duplicate_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=[1, 2, 2])
            problems = check(root)
            self.assertTrue(any("CV02" in p and "дубликат" in p for p in problems), problems)

    def test_missing_capabilities_file_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "ок\n"}, cv=None)
            problems = check(root)
            self.assertTrue(any("CAPABILITIES.md" in p for p in problems), problems)

    def test_prose_cv_mentions_are_not_table_rows(self) -> None:
        # «добавлены CV01–CV03» вне таблицы не считается за строки реестра.
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(
                Path(tmp),
                {"docs/CAPABILITIES.md": "В тексте CV01–CV03 упоминаются.\n"},
                cv=None,
            )
            problems = check(root)
            self.assertTrue(any("не найдено ни одной строки" in p for p in problems), problems)


class HelpersTest(unittest.TestCase):
    def test_extract_links(self) -> None:
        text = "см. [док](a/b.md \"Заголовок\") и ![img](c.png)\nвторой [якорь](#x)\n"
        links = extract_links(text)
        self.assertEqual(
            links,
            [(1, "a/b.md"), (1, "c.png"), (2, "#x")],
        )

    def test_is_external(self) -> None:
        self.assertTrue(is_external("https://example.com"))
        self.assertTrue(is_external("HTTPS://example.com"))
        self.assertTrue(is_external("mailto:a@b.c"))
        self.assertTrue(is_external("//cdn.example.com/x"))
        self.assertFalse(is_external("docs/x.md"))
        self.assertFalse(is_external("../x.md"))


class MainTest(unittest.TestCase):
    def test_main_ok_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[ok](a.md)\n", "a.md": "x\n"})
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--root", str(root)])
            self.assertEqual(code, 0)
            self.assertIn("docs ok", out.getvalue())

    def test_main_problems_return_one_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(Path(tmp), {"README.md": "[нет](missing.md)\n"})
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("missing.md", err.getvalue())


if __name__ == "__main__":
    unittest.main()
