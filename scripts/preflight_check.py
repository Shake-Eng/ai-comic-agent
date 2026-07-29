"""Public-repository preflight check. No model calls are made."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ["app.py", ".env.example", ".gitignore", "requirements.txt", "README.md"]
PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]

errors: list[str] = []
for name in REQUIRED:
    if not (ROOT / name).exists():
        errors.append(f"missing: {name}")
if (ROOT / ".env").exists():
    errors.append("real .env must not exist in public repository")

for path in ROOT.rglob("*"):
    if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
        continue
    if path.suffix.lower() not in {".py", ".md", ".txt", ".toml", ".yml", ".yaml", ".json"}:
        continue
    text = path.read_text(encoding="utf-8", errors="ignore")
    for pattern in PATTERNS:
        if pattern.search(text):
            errors.append(f"possible secret: {path.relative_to(ROOT)}")
            break

for path in ROOT.rglob("*.py"):
    if ".git" in path.parts or "__pycache__" in path.parts:
        continue
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    except (OSError, SyntaxError, UnicodeDecodeError) as error:
        errors.append(f"python syntax error: {path.relative_to(ROOT)}: {error}")

if errors:
    print("PRE-FLIGHT FAILED")
    for error in errors:
        print("-", error)
    raise SystemExit(1)
print("PRE-FLIGHT PASSED")
