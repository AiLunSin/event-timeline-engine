#!/usr/bin/env python3
"""Fail when tracked files contain obvious secrets or oversized artifacts."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

MAX_FILE_BYTES = 1_000_000
SKIP_FILES = {"scripts/check_secrets.py"}
SKIP_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".zip",
    ".gz",
    ".whl",
}
SECRET_PATTERNS = {
    "openai-style key": re.compile(r"sk-[A-Za-z0-9]{20,}"),
    "github token": re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    "aws access key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "google api key": re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    "slack token": re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    "private key block": re.compile(
        r"-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----"
    ),
}


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        check=True,
        capture_output=True,
    )
    return [
        name for name in result.stdout.decode("utf-8", "replace").split("\0") if name
    ]


def main() -> int:
    try:
        files = tracked_files()
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"secret scan failed: cannot list tracked files: {exc}")
        return 1

    errors: list[str] = []
    for name in files:
        path = Path(name)
        if name == ".env" or name.endswith("/.env"):
            errors.append(f"{name}: tracked .env file")
            continue
        if name.startswith("data/") or name.endswith((".db", ".sqlite", ".sqlite3")):
            errors.append(f"{name}: tracked database/data artifact")
            continue
        if not path.exists() or not path.is_file():
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            errors.append(f"{name}: file exceeds {MAX_FILE_BYTES} bytes")
            continue
        if name in SKIP_FILES or path.suffix.lower() in SKIP_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                errors.append(f"{name}: possible {label}")

    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(f"secret scan passed: {len(files)} tracked files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
