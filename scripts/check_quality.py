#!/usr/bin/env python3
"""Enforce repository language and function contracts without importing application code."""

import ast
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED = {
    ".git",
    ".local",
    ".venv",
    "data",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    "node_modules",
    "dist",
    "build",
}
TEXT_SUFFIXES = {".py", ".md", ".ts", ".tsx", ".css", ".graphql", ".yaml", ".toml", ".sh"}
CYRILLIC = re.compile(r"[\u0400-\u04ff]")


def check_source(path: Path) -> list[str]:
    """Report non-English source text and incomplete Python function contracts."""
    source = path.read_text()
    relative = path.relative_to(ROOT)
    errors = []
    for number, line in enumerate(source.splitlines(), start=1):
        if CYRILLIC.search(line):
            errors.append(f"{relative}:{number}: Project text must be English.")
    if path.suffix != ".py":
        return errors
    tree = ast.parse(source, filename=str(relative))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
            arguments += [arg for arg in (node.args.vararg, node.args.kwarg) if arg is not None]
            for argument in arguments:
                if argument.arg not in {"self", "cls"} and argument.annotation is None:
                    errors.append(f"{relative}:{node.lineno}: Annotate {node.name}.{argument.arg}.")
            if node.returns is None:
                errors.append(f"{relative}:{node.lineno}: Annotate the return type of {node.name}.")
            if not ast.get_docstring(node):
                errors.append(f"{relative}:{node.lineno}: Document {node.name} with a docstring.")
        if isinstance(node, ast.Name) and node.id == "Any":
            errors.append(f"{relative}:{node.lineno}: Replace Any with an explicit contract.")
        if isinstance(node, ast.Call):
            target = node.func
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
            if name in {"import_module", "__import__"}:
                errors.append(f"{relative}:{node.lineno}: Use explicit dependency composition.")
    return errors


def main() -> None:
    """Scan authored project files and fail when repository rules are violated."""
    errors = []
    for directory, children, files in os.walk(ROOT):
        children[:] = [name for name in children if name not in EXCLUDED]
        for filename in files:
            path = Path(directory) / filename
            if path.suffix in TEXT_SUFFIXES and not path.name.startswith(".env"):
                errors.extend(check_source(path))
    if errors:
        raise SystemExit("\n".join(errors))
    print("Quality checks passed: English source, typed signatures, docstrings, explicit imports.")


if __name__ == "__main__":
    main()
