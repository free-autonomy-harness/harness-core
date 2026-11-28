#!/usr/bin/env python3
"""Admin console для управления ключами и маршрутами провайдеров в harness-work.

Команды:
  list              — показать провайдеров, ключи и статусы маршрутов
  add-key           — добавить API ключ (секрет в GitHub)
  rotate-key        — сменить API ключ
  disable-key       — отключить ключ (переименовать в _DISABLED_)
  enable-key        — включить отключенный ключ
  delete-key        — удалить ключ полностью
  toggle-route      — включить/выключить маршрут (переменная GitHub)
  sync-disabled     — синхронизировать HERMES_DISABLED_ROUTES из статусов маршрутов

Секреты и переменные хранятся ТОЛЬКО в GitHub (harness-work), никогда в файлах.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.common import GitHub, GitHubError, HarnessError, env  # noqa: E402

# Известные маршруты (используются в work/check-models и agent chain)
KNOWN_ROUTES = [
    "glm-5.3-flash-nvidia",
    "nemotron-ultra-nvidia",
    "nemotron-super-vl-nvidia",
]

# Префиксы для секретов ключей
KEY_PREFIX = "HERMES_API_KEY_"
DISABLED_SUFFIX = "_DISABLED"

# Имя переменной для отключённых маршрутов
DISABLED_ROUTES_VAR = "HERMES_DISABLED_ROUTES"


def get_work_repo() -> str:
    """Получить репозиторий harness-work из переменной или использовать дефолт."""
    return env("WORK_REPO") or f"{env('GITHUB_REPOSITORY', required=True).split('/', 1)[0]}/harness-work"


def get_github() -> GitHub:
    """Создать клиент GitHub с токеном."""
    token = env("GH_TOKEN") or env("GITHUB_TOKEN")
    if not token:
        raise HarnessError("Нужен GH_TOKEN или GITHUB_TOKEN в окружении")
    return GitHub(token=token)


def list_secrets(gh: GitHub, repo: str) -> dict[str, Any]:
    """Получить список секретов репозитория."""
    try:
        data = gh.get(f"/repos/{repo}/actions/secrets")
        return {item["name"]: item for item in (data or {}).get("secrets", [])}
    except GitHubError as exc:
        if exc.status == 404:
            return {}
        raise


def list_variables(gh: GitHub, repo: str) -> dict[str, Any]:
    """Получить список переменных репозитория."""
    try:
        data = gh.get(f"/repos/{repo}/actions/variables")
        return {item["name"]: item for item in (data or {}).get("variables", [])}
    except GitHubError as exc:
        if exc.status == 404:
            return {}
        raise


def get_secret_value(gh: GitHub, repo: str, name: str) -> str | None:
    """Получить значение секрета (невозможно через API, возвращаем метаданные)."""
    # GitHub API не позволяет прочитать значение секрета — только метаданные.
    # Возвращаем None, но секрет существует.
    try:
        gh.get(f"/repos/{repo}/actions/secrets/{name}")
        return "***"
    except GitHubError as exc:
        if exc.status == 404:
            return None
        raise


def set_secret(gh: GitHub, repo: str, name: str, value: str) -> None:
    """Создать или обновить секрет."""
    # Сначала получаем публичный ключ для шифрования
    try:
        key_data = gh.get(f"/repos/{repo}/actions/secrets/public-key")
    except GitHubError as exc:
        if exc.status == 404:
            raise HarnessError(f"Репозиторий {repo} не найден или нет прав") from exc
        raise

    # Шифруем значение с помощью libsodium (PyNaCl)
    try:
        import nacl.public
        import nacl.encoding
    except ImportError as exc:
        raise HarnessError("PyNaCl обязателен для шифрования секретов: pip install pynacl") from exc

    public_key = nacl.public.PublicKey(key_data["key"], encoder=nacl.encoding.Base64Encoder())
    sealed_box = nacl.public.SealedBox(public_key)
    encrypted = sealed_box.encrypt(value.encode("utf-8"), encoder=nacl.encoding.Base64Encoder())

    payload = {
        "encrypted_value": encrypted.decode("utf-8"),
        "key_id": key_data["key_id"],
    }
    try:
        gh.put(f"/repos/{repo}/actions/secrets/{name}", payload)
    except GitHubError as exc:
        if exc.status != 404:
            raise
        gh.post(f"/repos/{repo}/actions/secrets", {**payload, "name": name})


def delete_secret(gh: GitHub, repo: str, name: str) -> None:
    """Удалить секрет."""
    try:
        gh.delete(f"/repos/{repo}/actions/secrets/{name}")
    except GitHubError as exc:
        if exc.status != 404:
            raise


def get_variable(gh: GitHub, repo: str, name: str) -> str | None:
    """Получить значение переменной."""
    try:
        data = gh.get(f"/repos/{repo}/actions/variables/{name}")
        return data.get("value")
    except GitHubError as exc:
        if exc.status == 404:
            return None
        raise


def set_variable(gh: GitHub, repo: str, name: str, value: str) -> None:
    """Создать или обновить переменную."""
    payload = {"name": name, "value": value}
    try:
        gh.patch(f"/repos/{repo}/actions/variables/{name}", payload)
    except GitHubError as exc:
        if exc.status != 404:
            raise
        gh.post(f"/repos/{repo}/actions/variables", payload)


def delete_variable(gh: GitHub, repo: str, name: str) -> None:
    """Удалить переменную."""
    try:
        gh.delete(f"/repos/{repo}/actions/variables/{name}")
    except GitHubError as exc:
        if exc.status != 404:
            raise


def cmd_list(args: argparse.Namespace) -> int:
    """Показать провайдеров, ключи и статусы маршрутов."""
    repo = get_work_repo()
    gh = get_github()

    print(f"📦 Репозиторий: {repo}")
    print()

    # Секреты (API ключи)
    secrets = list_secrets(gh, repo)
    key_secrets = {k: v for k, v in secrets.items() if k.startswith(KEY_PREFIX)}

    print("🔑 API ключи:")
    if not key_secrets:
        print("  (нет ключей)")
    else:
        for name in sorted(key_secrets.keys()):
            provider = name[len(KEY_PREFIX):]
            is_disabled = name.endswith(DISABLED_SUFFIX)
            status = "🔴 ОТКЛЮЧЁН" if is_disabled else "🟢 АКТИВЕН"
            display_name = provider.replace(DISABLED_SUFFIX, "") if is_disabled else provider
            print(f"  {display_name}: {status} (secret: {name})")

    print()

    # Переменные маршрутов
    variables = list_variables(gh, repo)
    disabled_routes_raw = get_variable(gh, repo, DISABLED_ROUTES_VAR)
    disabled_routes = set()
    if disabled_routes_raw:
        disabled_routes = {r.strip() for r in disabled_routes_raw.split(",") if r.strip()}

    print("🛣️  Маршруты:")
    for route in KNOWN_ROUTES:
        is_disabled = route in disabled_routes
        status = "🔴 ОТКЛЮЧЁН" if is_disabled else "🟢 АКТИВЕН"
        # Проверяем наличие соответствующего ключа
        key_name = f"{KEY_PREFIX}{route}"
        has_key = key_name in secrets or f"{key_name}{DISABLED_SUFFIX}" in secrets
        key_status = "🔑 есть" if has_key else "⚠️ нет ключа"
        print(f"  {route}: {status} ({key_status})")

    # Показываем также дополнительные переменные
    extra_vars = {k: v for k, v in variables.items() if k != DISABLED_ROUTES_VAR and k.startswith("HERMES_")}
    if extra_vars:
        print()
        print("🔧 Другие переменные HERMES_*:")
        for name, val in sorted(extra_vars.items()):
            print(f"  {name} = {val}")

    return 0


def cmd_add_key(args: argparse.Namespace) -> int:
    """Добавить API ключ."""
    repo = get_work_repo()
    gh = get_github()

    provider = args.provider.strip()
    if not provider:
        raise HarnessError("Укажите имя провайдера (например: glm-5.3-flash-nvidia)")

    key_name = f"{KEY_PREFIX}{provider}"
    secrets = list_secrets(gh, repo)

    if key_name in secrets:
        raise HarnessError(f"Ключ {key_name} уже существует. Используйте rotate-key для смены.")
    if f"{key_name}{DISABLED_SUFFIX}" in secrets:
        raise HarnessError(f"Ключ {key_name} существует в отключённом виде. Используйте enable-key.")

    value = args.value or input(f"Введите значение ключа для {provider}: ").strip()
    if not value:
        raise HarnessError("Значение ключа не может быть пустым")

    set_secret(gh, repo, key_name, value)
    print(f"✅ Ключ {key_name} добавлен в {repo}")
    return 0


def cmd_rotate_key(args: argparse.Namespace) -> int:
    """Сменить API ключ."""
    repo = get_work_repo()
    gh = get_github()

    provider = args.provider.strip()
    if not provider:
        raise HarnessError("Укажите имя провайдера")

    key_name = f"{KEY_PREFIX}{provider}"
    disabled_name = f"{key_name}{DISABLED_SUFFIX}"
    secrets = list_secrets(gh, repo)

    if key_name not in secrets and disabled_name not in secrets:
        raise HarnessError(f"Ключ {key_name} не найден. Сначала add-key.")

    value = args.value or input(f"Введите новое значение ключа для {provider}: ").strip()
    if not value:
        raise HarnessError("Значение ключа не может быть пустым")

    # Удаляем старый (активный или отключённый) и создаём новый активный
    if key_name in secrets:
        delete_secret(gh, repo, key_name)
    if disabled_name in secrets:
        delete_secret(gh, repo, disabled_name)

    set_secret(gh, repo, key_name, value)
    print(f"🔄 Ключ {key_name} заменён (rotated) в {repo}")
    return 0


def cmd_disable_key(args: argparse.Namespace) -> int:
    """Отключить ключ (переименовать в _DISABLED_)."""
    repo = get_work_repo()
    gh = get_github()

    provider = args.provider.strip()
    if not provider:
        raise HarnessError("Укажите имя провайдера")

    key_name = f"{KEY_PREFIX}{provider}"
    disabled_name = f"{key_name}{DISABLED_SUFFIX}"
    secrets = list_secrets(gh, repo)

    if key_name not in secrets:
        if disabled_name in secrets:
            print(f"ℹ️ Ключ {key_name} уже отключён")
            return 0
        raise HarnessError(f"Ключ {key_name} не найден")

    # Читать значение секрета через API нельзя, поэтому нужно запросить у пользователя
    # или удалить и попросить ввести заново при enable.
    # Здесь мы удаляем активный — значение теряется. Предупреждаем.
    if not args.force:
        confirm = input(f"⚠️ Значение ключа {key_name} будет утеряно (GitHub API не позволяет прочитать секрет). Продолжить? [y/N]: ")
        if confirm.lower() != "y":
            print("Отменено")
            return 1

    delete_secret(gh, repo, key_name)
    # Создаём заглушку как отключённый (пустое значение — просто маркер)
    set_secret(gh, repo, disabled_name, "DISABLED")
    print(f"🔴 Ключ {key_name} отключён (переименован в {disabled_name})")
    print("   При enable-key нужно будет ввести значение заново.")
    return 0


def cmd_enable_key(args: argparse.Namespace) -> int:
    """Включить отключенный ключ."""
    repo = get_work_repo()
    gh = get_github()

    provider = args.provider.strip()
    if not provider:
        raise HarnessError("Укажите имя провайдера")

    key_name = f"{KEY_PREFIX}{provider}"
    disabled_name = f"{key_name}{DISABLED_SUFFIX}"
    secrets = list_secrets(gh, repo)

    if disabled_name not in secrets:
        if key_name in secrets:
            print(f"ℹ️ Ключ {key_name} уже активен")
            return 0
        raise HarnessError(f"Отключённый ключ {disabled_name} не найден")

    value = args.value or input(f"Введите значение ключа для {provider}: ").strip()
    if not value:
        raise HarnessError("Значение ключа не может быть пустым")

    delete_secret(gh, repo, disabled_name)
    set_secret(gh, repo, key_name, value)
    print(f"🟢 Ключ {key_name} включен в {repo}")
    return 0


def cmd_delete_key(args: argparse.Namespace) -> int:
    """Удалить ключ полностью."""
    repo = get_work_repo()
    gh = get_github()

    provider = args.provider.strip()
    if not provider:
        raise HarnessError("Укажите имя провайдера")

    key_name = f"{KEY_PREFIX}{provider}"
    disabled_name = f"{key_name}{DISABLED_SUFFIX}"
    secrets = list_secrets(gh, repo)

    deleted = False
    if key_name in secrets:
        if not args.force:
            confirm = input(f"Удалить активный ключ {key_name}? [y/N]: ")
            if confirm.lower() != "y":
                print("Отменено")
                return 1
        delete_secret(gh, repo, key_name)
        deleted = True

    if disabled_name in secrets:
        if not args.force:
            confirm = input(f"Удалить отключённый ключ {disabled_name}? [y/N]: ")
            if confirm.lower() != "y":
                print("Отменено")
                return 1
        delete_secret(gh, repo, disabled_name)
        deleted = True

    if deleted:
        print(f"🗑️ Ключ(и) для {provider} удалены из {repo}")
    else:
        print(f"ℹ️ Ключ для {provider} не найден")
    return 0


def cmd_toggle_route(args: argparse.Namespace) -> int:
    """Включить/выключить маршрут."""
    repo = get_work_repo()
    gh = get_github()

    route = args.route.strip()
    if not route:
        raise HarnessError("Укажите имя маршрута")

    if route not in KNOWN_ROUTES:
        print(f"⚠️ Маршрут {route} не в известном списке: {KNOWN_ROUTES}")
        if not args.force:
            confirm = input("Продолжить с нестандартным маршрутом? [y/N]: ")
            if confirm.lower() != "y":
                return 1

    disabled_routes_raw = get_variable(gh, repo, DISABLED_ROUTES_VAR) or ""
    disabled_routes = {r.strip() for r in disabled_routes_raw.split(",") if r.strip()}

    if args.enable:
        if route not in disabled_routes:
            print(f"ℹ️ Маршрут {route} уже включен")
            return 0
        disabled_routes.discard(route)
        action = "включён"
    else:
        if route in disabled_routes:
            print(f"ℹ️ Маршрут {route} уже отключён")
            return 0
        disabled_routes.add(route)
        action = "отключён"

    new_value = ",".join(sorted(disabled_routes))
    set_variable(gh, repo, DISABLED_ROUTES_VAR, new_value)
    print(f"🛣️ Маршрут {route} {action}. HERMES_DISABLED_ROUTES = {new_value or '(пусто)'}")
    return 0


def cmd_sync_disabled(args: argparse.Namespace) -> int:
    """Синхронизировать HERMES_DISABLED_ROUTES из статусов маршрутов.

    Проверяет каждый известный маршрут: если у него нет активного ключа — добавляет
    в отключённые, если ключ есть — убирает из отключённых.
    """
    repo = get_work_repo()
    gh = get_github()

    secrets = list_secrets(gh, repo)
    disabled_routes_raw = get_variable(gh, repo, DISABLED_ROUTES_VAR) or ""
    disabled_routes = {r.strip() for r in disabled_routes_raw.split(",") if r.strip()}

    changes = []
    for route in KNOWN_ROUTES:
        key_name = f"{KEY_PREFIX}{route}"
        disabled_name = f"{key_name}{DISABLED_SUFFIX}"
        has_active_key = key_name in secrets
        is_disabled = route in disabled_routes

        if has_active_key and is_disabled:
            disabled_routes.discard(route)
            changes.append(f"{route}: убран из отключённых (ключ активен)")
        elif not has_active_key and not is_disabled:
            # Ключ отсутствует или отключён — маршрут должен быть отключён
            disabled_routes.add(route)
            changes.append(f"{route}: добавлен в отключённые (нет активного ключа)")

    if changes:
        new_value = ",".join(sorted(disabled_routes))
        set_variable(gh, repo, DISABLED_ROUTES_VAR, new_value)
        print("🔄 Синхронизация выполнена:")
        for c in changes:
            print(f"  - {c}")
        print(f"   HERMES_DISABLED_ROUTES = {new_value or '(пусто)'}")
    else:
        print("✅ Синхронизация не требуется — всё в порядке")

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Admin console для ключей и маршрутов harness-work",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  %(prog)s list
  %(prog)s add-key --provider glm-5.3-flash-nvidia --value sk-xxx
  %(prog)s rotate-key --provider nemotron-ultra-nvidia --value sk-yyy
  %(prog)s disable-key --provider nemotron-super-vl-nvidia
  %(prog)s enable-key --provider glm-5.3-flash-nvidia --value sk-zzz
  %(prog)s delete-key --provider old-provider
  %(prog)s toggle-route --route glm-5.3-flash-nvidia --disable
  %(prog)s toggle-route --route nemotron-ultra-nvidia --enable
  %(prog)s sync-disabled

Переменные окружения:
  GH_TOKEN / GITHUB_TOKEN — токен с правами repo, actions:write
  WORK_REPO — репозиторий harness-work (по умолчанию OWNER/harness-work)
  GITHUB_REPOSITORY — используется для вывода OWNER если WORK_REPO не задан
""",
    )
    parser.add_argument(
        "--repo",
        help="Переопределить WORK_REPO (формат owner/repo)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # list
    sub.add_parser("list", help="Показать провайдеров, ключи и статусы маршрутов")

    # add-key
    p_add = sub.add_parser("add-key", help="Добавить API ключ")
    p_add.add_argument("--provider", required=True, help="Имя провайдера/маршрута")
    p_add.add_argument("--value", help="Значение ключа (если не задано — спросит интерактивно)")

    # rotate-key
    p_rot = sub.add_parser("rotate-key", help="Сменить API ключ")
    p_rot.add_argument("--provider", required=True, help="Имя провайдера/маршрута")
    p_rot.add_argument("--value", help="Новое значение ключа")

    # disable-key
    p_dis = sub.add_parser("disable-key", help="Отключить ключ (переименовать в _DISABLED_)")
    p_dis.add_argument("--provider", required=True, help="Имя провайдера/маршрута")
    p_dis.add_argument("--force", action="store_true", help="Не спрашивать подтверждения")

    # enable-key
    p_en = sub.add_parser("enable-key", help="Включить отключенный ключ")
    p_en.add_argument("--provider", required=True, help="Имя провайдера/маршрута")
    p_en.add_argument("--value", help="Значение ключа (обязательно, старое утеряно)")

    # delete-key
    p_del = sub.add_parser("delete-key", help="Удалить ключ полностью")
    p_del.add_argument("--provider", required=True, help="Имя провайдера/маршрута")
    p_del.add_argument("--force", action="store_true", help="Не спрашивать подтверждения")

    # toggle-route
    p_tog = sub.add_parser("toggle-route", help="Включить/выключить маршрут")
    p_tog.add_argument("--route", required=True, help="Имя маршрута")
    grp = p_tog.add_mutually_exclusive_group(required=True)
    grp.add_argument("--enable", action="store_true", help="Включить маршрут")
    grp.add_argument("--disable", action="store_true", help="Выключить маршрут")
    p_tog.add_argument("--force", action="store_true", help="Не спрашивать для нестандартных маршрутов")

    # sync-disabled
    sub.add_parser("sync-disabled", help="Синхронизировать HERMES_DISABLED_ROUTES из статусов ключей")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Переопределение репозитория через --repo
    if args.repo:
        os.environ["WORK_REPO"] = args.repo

    try:
        if args.command == "list":
            return cmd_list(args)
        elif args.command == "add-key":
            return cmd_add_key(args)
        elif args.command == "rotate-key":
            return cmd_rotate_key(args)
        elif args.command == "disable-key":
            return cmd_disable_key(args)
        elif args.command == "enable-key":
            return cmd_enable_key(args)
        elif args.command == "delete-key":
            return cmd_delete_key(args)
        elif args.command == "toggle-route":
            return cmd_toggle_route(args)
        elif args.command == "sync-disabled":
            return cmd_sync_disabled(args)
        else:
            parser.error(f"Неизвестная команда: {args.command}")
    except HarnessError as exc:
        print(f"❌ Ошибка: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nПрервано", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())