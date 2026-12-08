#!/usr/bin/env python3
"""Док-гигиена core: относительные ссылки в *.md и нумерация CVxx.

Что проверяется (и только это):

1. **Относительные ссылки во всех ``*.md`` репозитория** (``docs/**``,
   корневые ``*.md``). Ссылка резолвится относительно файла, в котором она
   стоит. Якоря (``#...``) не проверяются; внешние ссылки (http(s), mailto,
   любой URI со схемой, protocol-relative ``//...``) не скачиваются.
   Берутся только inline-ссылки ``[текст](dest)`` / ``![alt](dest)``, в том
   числе с dest в угловых скобках (``<path with spaces>``) и с необязательным
   title после dest. Reference-style ссылки в репозитории не используются.

2. **Нумерация CVxx в ``docs/CAPABILITIES.md``**: строки таблицы
   (``| CVnn | ...``) должны быть непрерывны начиная с ``CV01`` — каждая
   пропущенная или задвоенная запись сообщается отдельно.

Повод (2026-12-08): в ``docs/plan/WORKSPACE.md`` было 10 битых относительных
ссылок — рассчитывались от корня репо, а файл лежит в ``docs/plan/`` (на
GitHub 404). Этот скрипт — регрессия: битая ссылка или дыра в нумерации
роняют CI (шаг ``Docs check`` в ``.github/workflows/ci.yml``).

CLI::

    python3 scripts/check_docs.py [--root PATH]

Код возврата: 0 — чисто, 1 — есть проблемы (список в stderr).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]

# Каталоги, которые не сканируем: скрытые (.git, .github, ...), зависимости,
# кэши. Остальное в репо — часть документации.
SKIP_DIRS = {".git", ".github", "node_modules", "__pycache__", ".venv", "venv"}

# Inline-ссылка: опциональный '!' (картинка), [текст](dest).
# dest — либо в <угловых скобках>, либо «голый» токен без пробела; после dest
# допустим необязательный title ("..." / '...'), который отбрасывается.
LINK_RE = re.compile(
    r"!?\[[^\]\n]*\]\(\s*(?:<([^>]+)>|([^)\s]+))(?:\s+[^)]*)?\)"
)

# URI со схемой: scheme:... — внешняя ссылка, не проверяем.
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")

# Строка таблицы возможностей: | CV01 | ... |
CV_ROW_RE = re.compile(r"^\|\s*CV(\d+)\s*\|", re.MULTILINE)

CAPABILITIES_REL = Path("docs") / "CAPABILITIES.md"


def iter_markdown_files(root: Path) -> list[Path]:
    """Все *.md под root, кроме служебных каталогов. Детерминированный порядок."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
        )
        for name in filenames:
            if name.lower().endswith(".md"):
                found.append(Path(dirpath) / name)
    return sorted(found)


def extract_links(text: str) -> list[tuple[int, str]]:
    """(номер строки, dest) для каждой inline-ссылки в тексте."""
    links: list[tuple[int, str]] = []
    for match in LINK_RE.finditer(text):
        dest = match.group(1) if match.group(1) is not None else match.group(2)
        line = text.count("\n", 0, match.start()) + 1
        links.append((line, dest.strip()))
    return links


def _split_fragment(dest: str) -> str:
    """Отбросить #якорь (якоря не проверяем)."""
    return dest.split("#", 1)[0]


def is_external(dest: str) -> bool:
    """http(s), mailto, любая схема, protocol-relative — внешние, не качаем."""
    return bool(SCHEME_RE.match(dest)) or dest.startswith("//")


def check_links(root: Path, md_path: Path) -> list[str]:
    """Битые относительные ссылки одного файла. Пути в сообщениях — от root."""
    problems: list[str] = []
    try:
        rel = md_path.relative_to(root)
    except ValueError:
        rel = md_path
    text = md_path.read_text(encoding="utf-8")
    for line, dest in extract_links(text):
        if is_external(dest):
            continue
        target = _split_fragment(dest).strip()
        if not target:
            continue  # чистая #якорь
        target = _percent_decode(target)
        resolved = md_path.parent / target
        if not resolved.exists():
            problems.append(f"{rel}:{line}: битая ссылка: {dest}")
    return problems


def _percent_decode(target: str) -> str:
    """%XX-декодирование путей (%20 и т.п.) без декодирования %-непоследовательностей."""
    try:
        return unquote(target, errors="strict")
    except Exception:  # noqa: BLE001 — битый escape не должен ронять проверку
        return target


def check_capabilities(root: Path) -> list[str]:
    """Нумерация CVxx в docs/CAPABILITIES.md: непрерывна начиная с CV01."""
    problems: list[str] = []
    path = root / CAPABILITIES_REL
    if not path.is_file():
        return [f"{CAPABILITIES_REL}: файл не найден"]
    text = path.read_text(encoding="utf-8")
    numbers = [int(m.group(1)) for m in CV_ROW_RE.finditer(text)]
    if not numbers:
        return [f"{CAPABILITIES_REL}: не найдено ни одной строки таблицы CVxx"]
    counts = Counter(numbers)
    top = max(numbers)
    present = set(numbers)
    for n in range(1, top + 1):
        if n not in present:
            problems.append(f"{CAPABILITIES_REL}: отсутствует CV{n:02d} (нумерация должна быть непрерывной с CV01)")
    for n in sorted(n for n, c in counts.items() if c > 1):
        problems.append(f"{CAPABILITIES_REL}: дубликат CV{n:02d} ({counts[n]} шт.)")
    return problems


def check(root: Path) -> list[str]:
    """Все проверки. Список проблем; пустой — значит чисто."""
    root = root.resolve()
    problems: list[str] = []
    md_files = iter_markdown_files(root)
    for md_path in md_files:
        problems.extend(check_links(root, md_path))
    problems.extend(check_capabilities(root))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="корень репозитория (по умолчанию — репозиторий этого скрипта)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if not root.is_dir():
        parser.error(f"--root не каталог: {root}")
    problems = check(root)
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        print(f"docs check failed: {len(problems)} проблем(а)", file=sys.stderr)
        return 1
    md_count = len(iter_markdown_files(root))
    print(f"docs ok: {md_count} md-файлов, ссылки и нумерация CVxx в порядке")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
