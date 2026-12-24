# -*- coding: utf-8 -*-
import pathlib


ROOT = pathlib.Path(__file__).resolve().parents[1]
PATTERNS = ("*.py", "*.json", "*.md", "*.txt")
BAD_MARKERS = (chr(0x00C3), chr(0x00C2), "\ufffd")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "build", "dist"}


def iter_files():
    for pattern in PATTERNS:
        for path in ROOT.rglob(pattern):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            yield path


def main():
    failures = []
    for path in iter_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            failures.append(f"{path.relative_to(ROOT)}: no es UTF-8 ({exc})")
            continue
        for marker in BAD_MARKERS:
            if marker in text:
                failures.append(f"{path.relative_to(ROOT)}: posible mojibake '{marker}'")
                break

    if failures:
        raise SystemExit("\n".join(failures))
    print("encoding ok")


if __name__ == "__main__":
    main()
