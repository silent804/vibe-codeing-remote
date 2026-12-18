#!/usr/bin/env python3
"""Deterministic repository guardrail checks (stdlib only)."""

from __future__ import annotations

import ast
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "g9n9n_remote"


def check_evdev_imports() -> list[str]:
    errors: list[str] = []
    allowed = {PKG_DIR / "evdev_adapter.py"}
    for path in sorted(PKG_DIR.glob("*.py")):
        if path in allowed:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and any(alias.name == "evdev" for alias in node.names):
                errors.append(f"{path.relative_to(ROOT)}:{node.lineno}: direct 'import evdev' only allowed in evdev_adapter.py")
            elif isinstance(node, ast.ImportFrom) and node.module == "evdev":
                errors.append(f"{path.relative_to(ROOT)}:{node.lineno}: 'from evdev' only allowed in evdev_adapter.py")
    return errors


def check_no_shell_true() -> list[str]:
    errors: list[str] = []
    for path in sorted(PKG_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        errors.append(f"{path.relative_to(ROOT)}:{node.lineno}: shell=True is banned")
    return errors


def check_web_ui_no_inner_html() -> list[str]:
    web_ui = PKG_DIR / "web_ui.py"
    errors: list[str] = []
    for lineno, line in enumerate(web_ui.read_text(encoding="utf-8").splitlines(), start=1):
        if "innerHTML" in line:
            errors.append(f"{web_ui.relative_to(ROOT)}:{lineno}: innerHTML is banned; use DOM APIs")
    return errors


def check_skill_discovery_follows_symlinks() -> list[str]:
    sd = PKG_DIR / "skill_discovery.py"
    errors: list[str] = []
    for lineno, line in enumerate(sd.read_text(encoding="utf-8").splitlines(), start=1):
        if ".glob(" in line or ".rglob(" in line:
            errors.append(f"{sd.relative_to(ROOT)}:{lineno}: use os.walk(..., followlinks=True) instead of Path.glob/rglob")
    return errors


def check_type_checking_future_annotations() -> list[str]:
    errors: list[str] = []
    for path in sorted(PKG_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "TYPE_CHECKING" in text and "from __future__ import annotations" not in text:
            errors.append(
                f"{path.relative_to(ROOT)}: uses TYPE_CHECKING without 'from __future__ import annotations'"
            )
    return errors


def main() -> int:
    errors = [
        *check_evdev_imports(),
        *check_no_shell_true(),
        *check_web_ui_no_inner_html(),
        *check_skill_discovery_follows_symlinks(),
        *check_type_checking_future_annotations(),
    ]
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("All deterministic checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
