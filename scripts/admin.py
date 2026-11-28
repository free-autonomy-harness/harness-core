#!/usr/bin/env python3
"""Admin console для FAH: управление провайдерами, API ключами и маршрутами.

Секреты (API ключи) хранятся только в GitHub Secrets репозитория harness-work.
Маршруты (вкл/выкл) хранятся в GitHub Variables репозитория harness-work.
Никакие секреты не записываются в файлы репозитория.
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

from scripts.common import GitHub, HarnessError, env  # noqa: E402

# Известные провайдеры и их префиксы секретов
PROVIDERS = {
    "nvidia": {
        "name": "NVIDIA NIM",
        "secret_prefix": "NVIDIA_API_KEY",
        "models": [
            "glm-5.3-flash-nvidia",
            "nemotron-ultra-nvidia",
            "nemotron-super-vl-nvidia",
        ],
    },
    "openai": {
        "name": "OpenAI",
        "secret_prefix": "OPENAI_API_KEY",
        "models": ["gpt-4o", "gpt-4o-mini", "o1-preview"],
    },
    "anthropic": {
        "name": "Anthropic",
        "secret_prefix": "ANTHROPIC_API_KEY",
        "models": ["claude-3-5-sonnet", "claude-3-5-haiku", "claude-3-opus"],
    },
}

# Префикс для переменных маршрутов
ROUTE_VAR_PREFIX = "HERMES_ROUTE_"

# Переменная для отключённых маршрутов (управляется check-models)
DISABLED_ROUTES_VAR = "HERMES_DISABLED_ROUTES"


def log(message: str) -> None:
    print(f"[admin] {message}", flush=True)


def error(message: str) -> int:
    print(f"ошибка: {message}", file=sys.stderr)
    return 1


def get_work_repo() -> str:
    """Получить имя репозитория harness-work из переменных окружения или по умолчанию."""
    work_repo = env("WORK_REPO")
    if work_repo:
        return work_repo
    core_repo = env("GITHUB_REPOSITORY", required=True)
    owner = core_repo.split("/", 1)[0]
    return f"{owner}/harness-work"


def get_github_client() -> GitHub:
    """Создать клиент GitHub с токеном из окружения."""
    return GitHub()


def list_secrets(github: GitHub, repo: str) -> dict[str, Any]:
    """Получить список секретов репозитория."""
    try:
        data = github.get(f"/repos/{repo}/actions/secrets")
        return data or {}
    except HarnessError as exc:
        if exc.status == 404:
            return {}
        raise


def list_variables(github: GitHub, repo: str) -> dict[str, Any]:
    """Получить список переменных репозитория."""
    try:
        data = github.get(f"/repos/{repo}/actions/variables")
        return data or {}
    except HarnessError as exc:
        if exc.status == 404:
            return {}
        raise


def get_secret_value(github: GitHub, repo: str, name: str) -> str | None:
    """Получить значение секрета (невозможно через API, проверяем только наличие)."""
    # GitHub API не позволяет читать значения секретов, только метаданные
    try:
        github.get(f"/repos/{repo}/actions/secrets/{name}")
        return "***"  # секрет существует
    except HarnessError as exc:
        if exc.status == 404:
            return None
        raise


def set_secret(github: GitHub, repo: str, name: str, value: str) -> None:
    """Создать или обновить секрет."""
    # Сначала получаем публичный ключ для шифрования
    try:
        key_data = github.get(f"/repos/{repo}/actions/secrets/public-key")
    except HarnessError as exc:
        raise HarnessError(f"не удалось получить публичный ключ: {exc}")

    key_id = key_data["key_id"]
    public_key = key_data["key"]

    # Шифруем значение с помощью libsodium (PyNaCl)
    try:
        import nacl.bindings
        import nacl.encoding
        import nacl.public
    except ImportError as exc:
        raise HarnessError("PyNaCl required for secret encryption: pip install pynacl") from exc

    # Преобразуем base64 публичный ключ в bytes
    public_key_bytes = nacl.encoding.Base64Encoder.decode(public_key.encode())
    sealed_box = nacl.public.SealedBox(nacl.public.PublicKey(public_key_bytes))
    encrypted = sealed_box.encrypt(value.encode())
    encrypted_b64 = nacl.encoding.Base64Encoder.encode(encrypted).decode()

    payload = {"encrypted_value": encrypted_b64, "key_id": key_id}
    github.put(f"/repos/{repo}/actions/secrets/{name}", payload)


def delete_secret(github: GitHub, repo: str, name: str) -> None:
    """Удалить секрет."""
    github.delete(f"/repos/{repo}/actions/secrets/{name}")


def get_variable(github: GitHub, repo: str, name: str) -> str | None:
    """Получить значение переменной."""
    try:
        data = github.get(f"/repos/{repo}/actions/variables/{name}")
        return data.get("value")
    except HarnessError as exc:
        if exc.status == 404:
            return None
        raise


def set_variable(github: GitHub, repo: str, name: str, value: str) -> None:
    """Создать или обновить переменную."""
    payload = {"name": name, "value": value}
    try:
        github.patch(f"/repos/{repo}/actions/variables/{name}", payload)
    except HarnessError as exc:
        if exc.status == 404:
            github.post(f"/repos/{repo}/actions/variables", payload)
        else:
            raise


def delete_variable(github: GitHub, repo: str, name: str) -> None:
    """Удалить переменную."""
    github.delete(f"/repos/{repo}/actions/variables/{name}")


def cmd_list(args: argparse.Namespace) -> int:
    """Показать провайдеров, ключи и статусы маршрутов."""
    work_repo = get_work_repo()
    github = get_github_client()

    print(f"\n=== Админ-консоль FAH: {work_repo} ===\n")

    # Секреты
    secrets_data = list_secrets(github, work_repo)
    secrets = {s["name"]: s for s in secrets_data.get("secrets", [])}

    # Переменные
    vars_data = list_variables(github, work_repo)
    variables = {v["name"]: v["value"] for v in vars_data.get("variables", [])}

    # Провайдеры и ключи
    print("📦 ПРОВАЙДЕРЫ И API КЛЮЧИ:")
    print("-" * 60)
    any_keys = False
    for provider_id, info in PROVIDERS.items():
        prefix = info["secret_prefix"]
        # Ищем секреты с этим префиксом (например, NVIDIA_API_KEY, NVIDIA_API_KEY_2)
        provider_secrets = [name for name in secrets if name.startswith(prefix)]
        if provider_secrets:
            any_keys = True
            print(f"\n  {info['name']} ({provider_id}):")
            for sec_name in sorted(provider_secrets):
                # Проверяем, есть ли отключение для этого ключа
                disabled_var = f"{ROUTE_VAR_PREFIX}{sec_name}_DISABLED"
                status = "🔴 отключён" if variables.get(disabled_var) == "true" else "🟢 активен"
                # Определяем модель/маршрут для этого ключа
                suffix = sec_name[len(prefix):]
                model_hint = suffix.lstrip("_").lower() or "default"
                print(f"    • {sec_name} — {status} (модель: {model_hint})")
        else:
            print(f"\n  {info['name']} ({provider_id}): ключи не настроены")

    if not any_keys:
        print("  (нет настроенных ключей)")

    # Маршруты
    print("\n\n🛣 МАРШРУТЫ (work/check-models):")
    print("-" * 60)

    # Собираем все известные маршруты из провайдеров
    all_routes = []
    for provider_id, info in PROVIDERS.items():
        for model in info["models"]:
            route_name = f"{provider_id}/{model}"
            all_routes.append(route_name)

    # Добавляем маршруты из переменных (на случай кастомных)
    for var_name in variables:
        if var_name.startswith(ROUTE_VAR_PREFIX) and not var_name.endswith("_DISABLED"):
            route = var_name[len(ROUTE_VAR_PREFIX):].lower().replace("_", "-")
            if route not in all_routes:
                all_routes.append(route)

    disabled_raw = variables.get(DISABLED_ROUTES_VAR, "")
    disabled_set = set(disabled_raw.split(",")) if disabled_raw else set()

    if all_routes:
        for route in sorted(all_routes):
            disabled = route in disabled_set
            status = "🔴 отключён" if disabled else "🟢 активен"
            print(f"  • {route} — {status}")
    else:
        print("  (нет известных маршрутов)")

    # Отключённые через check-models
    if disabled_set:
        extra = disabled_set - set(all_routes)
        if extra:
            print("\n  ⚠ Дополнительно отключены (не в списке провайдеров):")
            for r in sorted(extra):
                print(f"    • {r}")

    print("\n")
    return 0


def cmd_add_key(args: argparse.Namespace) -> int:
    """Добавить новый API ключ для провайдера."""
    work_repo = get_work_repo()
    github = get_github_client()

    provider_id = args.provider.lower()
    if provider_id not in PROVIDERS:
        return error(f"неизвестный провайдер: {provider_id}. Доступные: {', '.join(PROVIDERS)}")

    info = PROVIDERS[provider_id]
    prefix = info["secret_prefix"]

    # Определяем имя секрета
    if args.name:
        secret_name = f"{prefix}_{args.name.upper()}"
    else:
        # Автонумерация: ищем существующие и берём следующий номер
        existing = github.get(f"/repos/{work_repo}/actions/secrets") or {}
        existing_names = [s["name"] for s in existing.get("secrets", []) if s["name"].startswith(prefix)]
        nums = []
        for name in existing_names:
            suffix = name[len(prefix):].lstrip("_")
            if suffix.isdigit():
                nums.append(int(suffix))
        next_num = max(nums) + 1 if nums else 1
        secret_name = f"{prefix}_{next_num}"

    # Читаем значение ключа
    if args.value:
        key_value = args.value
    elif args.file:
        key_value = Path(args.file).read_text(encoding="utf-8").strip()
    else:
        # Интерактивный ввод (скрытый)
        try:
            import getpass
            key_value = getpass.getpass(f"Введите API ключ для {secret_name}: ").strip()
        except (EOFError, KeyboardInterrupt):
            return error("ввод прерван")

    if not key_value:
        return error("пустое значение ключа")

    try:
        set_secret(github, work_repo, secret_name, key_value)
        log(f"секрет {secret_name} создан в {work_repo}")
    except HarnessError as exc:
        return error(f"не удалось создать секрет: {exc}")

    # Если указан маршрут, создаём переменную для него
    if args.route:
        route_var = f"{ROUTE_VAR_PREFIX}{args.route.upper().replace('-', '_')}"
        set_variable(github, work_repo, route_var, "enabled")
        log(f"маршрут {args.route} включён (переменная {route_var})")

    print(f"✅ Ключ добавлен: {secret_name}")
    print(f"   Провайдер: {info['name']}")
    if args.route:
        print(f"   Маршрут: {args.route} (включён)")
    return 0


def cmd_rotate_key(args: argparse.Namespace) -> int:
    """Ротировать (заменить) существующий API ключ."""
    work_repo = get_work_repo()
    github = get_github_client()

    secret_name = args.secret_name

    # Проверяем, что секрет существует
    try:
        github.get(f"/repos/{work_repo}/actions/secrets/{secret_name}")
    except HarnessError as exc:
        if exc.status == 404:
            return error(f"секрет не найден: {secret_name}")
        raise

    # Читаем новое значение
    if args.value:
        key_value = args.value
    elif args.file:
        key_value = Path(args.file).read_text(encoding="utf-8").strip()
    else:
        try:
            import getpass
            key_value = getpass.getpass(f"Введите новый API ключ для {secret_name}: ").strip()
        except (EOFError, KeyboardInterrupt):
            return error("ввод прерван")

    if not key_value:
        return error("пустое значение ключа")

    try:
        set_secret(github, work_repo, secret_name, key_value)
        log(f"секрет {secret_name} обновлён в {work_repo}")
    except HarnessError as exc:
        return error(f"не удалось обновить секрет: {exc}")

    print(f"🔄 Ключ ротирован: {secret_name}")
    return 0


def cmd_disable_key(args: argparse.Namespace) -> int:
    """Отключить API ключ (через переменную маршрута)."""
    work_repo = get_work_repo()
    github = get_github_client()

    secret_name = args.secret_name

    # Проверяем, что секрет существует
    try:
        github.get(f"/repos/{work_repo}/actions/secrets/{secret_name}")
    except HarnessError as exc:
        if exc.status == 404:
            return error(f"секрет не найден: {secret_name}")
        raise

    # Отключаем через переменную
    disabled_var = f"{ROUTE_VAR_PREFIX}{secret_name}_DISABLED"
    set_variable(github, work_repo, disabled_var, "true")
    log(f"ключ {secret_name} отключён через {disabled_var}")

    print(f"🔴 Ключ отключён: {secret_name}")
    print(f"   Переменная {disabled_var} = true")
    return 0


def cmd_enable_key(args: argparse.Namespace) -> int:
    """Включить ранее отключённый API ключ."""
    work_repo = get_work_repo()
    github = get_github_client()

    secret_name = args.secret_name

    # Проверяем, что секрет существует
    try:
        github.get(f"/repos/{work_repo}/actions/secrets/{secret_name}")
    except HarnessError as exc:
        if exc.status == 404:
            return error(f"секрет не найден: {secret_name}")
        raise

    # Включаем через переменную
    disabled_var = f"{ROUTE_VAR_PREFIX}{secret_name}_DISABLED"
    set_variable(github, work_repo, disabled_var, "false")
    log(f"ключ {secret_name} включён через {disabled_var}")

    print(f"🟢 Ключ включён: {secret_name}")
    print(f"   Переменная {disabled_var} = false")
    return 0


def cmd_delete_key(args: argparse.Namespace) -> int:
    """Удалить API ключ (секрет) полностью."""
    work_repo = get_work_repo()
    github = get_github_client()

    secret_name = args.secret_name

    if not args.force:
        confirm = input(f"Удалить секрет {secret_name}? Это необратимо. (yes/no): ").strip().lower()
        if confirm != "yes":
            print("Отменено.")
            return 0

    try:
        delete_secret(github, work_repo, secret_name)
        log(f"секрет {secret_name} удалён из {work_repo}")
    except HarnessError as exc:
        if exc.status == 404:
            return error(f"секрет не найден: {secret_name}")
        raise

    # Также удаляем связанную переменную отключения
    disabled_var = f"{ROUTE_VAR_PREFIX}{secret_name}_DISABLED"
    try:
        delete_variable(github, work_repo, disabled_var)
    except HarnessError:
        pass

    print(f"🗑 Секрет удалён: {secret_name}")
    return 0


def cmd_toggle_route(args: argparse.Namespace) -> int:
    """Включить/выключить маршрут."""
    work_repo = get_work_repo()
    github = get_github_client()

    route = args.route
    action = args.action.lower()

    if action not in ("enable", "disable", "on", "off"):
        return error("action должен быть: enable, disable, on, off")

    enabled = action in ("enable", "on")
    route_var = f"{ROUTE_VAR_PREFIX}{route.upper().replace('-', '_')}"

    set_variable(github, work_repo, route_var, "enabled" if enabled else "disabled")
    log(f"маршрут {route} {'включён' if enabled else 'выключен'} ({route_var})")

    # Также обновляем HERMES_DISABLED_ROUTES для совместимости с check-models
    vars_data = list_variables(github, work_repo)
    variables = {v["name"]: v["value"] for v in vars_data.get("variables", [])}
    disabled_raw = variables.get(DISABLED_ROUTES_VAR, "")
    disabled_set = set(disabled_raw.split(",")) if disabled_raw else set()

    if enabled:
        disabled_set.discard(route)
    else:
        disabled_set.add(route)

    new_disabled = ",".join(sorted(disabled_set))
    set_variable(github, work_repo, DISABLED_ROUTES_VAR, new_disabled)
    log(f"обновлён {DISABLED_ROUTES_VAR} = {new_disabled}")

    print(f"{'🟢' if enabled else '🔴'} Маршрут {route} {'включён' if enabled else 'выключен'}")
    print(f"   {DISABLED_ROUTES_VAR} = {new_disabled}")
    return 0


def cmd_sync_disabled(args: argparse.Namespace) -> int:
    """Синхронизировать HERMES_DISABLED_ROUTES с индивидуальными переменными маршрутов."""
    work_repo = get_work_repo()
    github = get_github_client()

    vars_data = list_variables(github, work_repo)
    variables = {v["name"]: v["value"] for v in vars_data.get("variables", [])}

    disabled_set = set()
    for var_name, value in variables.items():
        if var_name.startswith(ROUTE_VAR_PREFIX) and not var_name.endswith("_DISABLED"):
            if value.lower() == "disabled":
                route = var_name[len(ROUTE_VAR_PREFIX):].lower().replace("_", "-")
                disabled_set.add(route)
        elif var_name.endswith("_DISABLED") and value.lower() == "true":
            # Из переменных ключей
            prefix_part = var_name[: -len("_DISABLED")]
            if prefix_part.startswith(ROUTE_VAR_PREFIX):
                route = prefix_part[len(ROUTE_VAR_PREFIX):].lower().replace("_", "-")
                disabled_set.add(route)

    new_disabled = ",".join(sorted(disabled_set))
    set_variable(github, work_repo, DISABLED_ROUTES_VAR, new_disabled)
    log(f"синхронизирован {DISABLED_ROUTES_VAR} = {new_disabled}")

    print(f"🔄 Синхронизация завершена")
    print(f"   {DISABLED_ROUTES_VAR} = {new_disabled}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  python scripts/admin.py list
  python scripts/admin.py add-key --provider nvidia --route nemotron-ultra-nvidia
  python scripts/admin.py add-key --provider openai --name primary --value sk-xxx
  python scripts/admin.py rotate-key --secret-name NVIDIA_API_KEY_1
  python scripts/admin.py disable-key --secret-name NVIDIA_API_KEY_1
  python scripts/admin.py enable-key --secret-name NVIDIA_API_KEY_1
  python scripts/admin.py delete-key --secret-name NVIDIA_API_KEY_1 --force
  python scripts/admin.py toggle-route --route nemotron-ultra-nvidia --action disable
  python scripts/admin.py sync-disabled
        """,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # list
    subparsers.add_parser("list", help="Показать провайдеров, ключи и маршруты")

    # add-key
    p_add = subparsers.add_parser("add-key", help="Добавить новый API ключ")
    p_add.add_argument("--provider", required=True, help="ID провайдера (nvidia, openai, anthropic)")
    p_add.add_argument("--name", help="Суффикс имени секрета (например, PRIMARY -> NVIDIA_API_KEY_PRIMARY)")
    p_add.add_argument("--value", help="Значение ключа (если не задано — запрос интерактивно)")
    p_add.add_argument("--file", help="Файл со значением ключа")
    p_add.add_argument("--route", help="Имя маршрута для включения (например, nemotron-ultra-nvidia)")

    # rotate-key
    p_rotate = subparsers.add_parser("rotate-key", help="Заменить значение существующего ключа")
    p_rotate.add_argument("--secret-name", required=True, help="Имя секрета (например, NVIDIA_API_KEY_1)")
    p_rotate.add_argument("--value", help="Новое значение ключа")
    p_rotate.add_argument("--file", help="Файл с новым значением ключа")

    # disable-key
    p_disable = subparsers.add_parser("disable-key", help="Отключить ключ (через переменную)")
    p_disable.add_argument("--secret-name", required=True, help="Имя секрета")

    # enable-key
    p_enable = subparsers.add_parser("enable-key", help="Включить ранее отключённый ключ")
    p_enable.add_argument("--secret-name", required=True, help="Имя секрета")

    # delete-key
    p_delete = subparsers.add_parser("delete-key", help="Удалить секрет полностью")
    p_delete.add_argument("--secret-name", required=True, help="Имя секрета")
    p_delete.add_argument("--force", action="store_true", help="Не спрашивать подтверждение")

    # toggle-route
    p_toggle = subparsers.add_parser("toggle-route", help="Включить/выключить маршрут")
    p_toggle.add_argument("--route", required=True, help="Имя маршрута (например, nemotron-ultra-nvidia)")
    p_toggle.add_argument("--action", required=True, choices=["enable", "disable", "on", "off"], help="Действие")

    # sync-disabled
    subparsers.add_parser("sync-disabled", help="Синхронизировать HERMES_DISABLED_ROUTES с переменными маршрутов")

    args = parser.parse_args(argv)

    # Проверяем наличие токена
    if not (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
        return error("нужен GH_TOKEN или GITHUB_TOKEN в окружении")

    # Проверяем PyNaCl для операций с секретами
    if args.command in ("add-key", "rotate-key"):
        try:
            import nacl  # noqa: F401
        except ImportError:
            return error("PyNaCl required: pip install pynacl")

    commands = {
        "list": cmd_list,
        "add-key": cmd_add_key,
        "rotate-key": cmd_rotate_key,
        "disable-key": cmd_disable_key,
        "enable-key": cmd_enable_key,
        "delete-key": cmd_delete_key,
        "toggle-route": cmd_toggle_route,
        "sync-disabled": cmd_sync_disabled,
    }

    return commands[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())