#!/usr/bin/env python3
"""Диагностика App-ключа: печатает отпечаток ключа и данные самого App.

Секрет никогда не выводится — только SHA-256 от публичной части ключа.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path


def log(message: str) -> None:
    print(f"[app-check] {message}", flush=True)


def main() -> int:
    key = os.environ.get("APP_PRIVATE_KEY", "").strip()
    token = os.environ.get("GH_TOKEN", "").strip()
    if not key:
        print("error: APP_PRIVATE_KEY is empty", file=sys.stderr)
        return 1
    if not token:
        print("error: GH_TOKEN is empty", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="harness-app-check-") as tmp:
        path = Path(tmp) / "key.pem"
        path.write_text(key + "\n", encoding="utf-8")
        path.chmod(0o600)
        check = subprocess.run(
            ["openssl", "pkey", "-in", str(path), "-noout", "-check"],
            text=True,
            capture_output=True,
        )
        log(f"openssl check: rc={check.returncode} {(check.stdout + check.stderr).strip()[:200]}")
        if check.returncode != 0:
            return 1
        fingerprint = subprocess.run(
            "openssl rsa -in %s -pubout -outform DER 2>/dev/null | openssl dgst -sha256 -binary | openssl base64 -A"
            % str(path),
            shell=True,
            text=True,
            capture_output=True,
        ).stdout.strip()
        log(f"key fingerprint (sha256 of public key): {fingerprint}")

    req = urllib.request.Request(
        "https://api.github.com/app",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "free-autonomy-harness-app-check",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        import json

        data = json.loads(resp.read())
    log(f"app id={data.get('id')} slug={data.get('slug')} name={data.get('name')} installations={data.get('installations_count')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
