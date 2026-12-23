"""Detect supported source files in a codebase."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

CODE_EXT = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java",
    ".kt", ".rb", ".php", ".cs", ".swift", ".vue", ".svelte",
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl",
}  # fmt: skip
DOC_EXT = {".md", ".mdx", ".txt", ".rst"}
SCHEMA_EXT = {".sql", ".prisma"}
CONFIG_NAMES = {"package.json", "tsconfig.json", "tsconfig.base.json", "jsconfig.json", "go.mod", "Cargo.toml"}
SKIP_DIRS = {
    ".git", "node_modules", "dist", "build", ".next", ".venv", "venv", "__pycache__",
    ".tox", "coverage", ".okad", "okad-out", ".turbo", "vendor", "third_party", "target", ".idea", ".vscode",
}  # fmt: skip
SENSITIVE_NAMES = {"credentials.json", "secrets.yaml", "id_rsa"}


def detect(root: Path) -> dict[str, Any]:
    root = root.resolve()
    files: dict[str, list[str]] = {"code": [], "docs": [], "schema": [], "config": []}
    by_ext: Counter[str] = Counter()
    skipped_sensitive = 0
    size = 0

    for rel in sorted(_git_files(root) or _walk_files(root)):
        *dirs, name = rel.split("/")
        if not SKIP_DIRS.isdisjoint(dirs):
            continue
        if name in SENSITIVE_NAMES or name.startswith(".env"):
            skipped_sensitive += 1
            continue
        ext = os.path.splitext(name)[1].lower()
        group = (
            "code" if ext in CODE_EXT
            else "docs" if ext in DOC_EXT
            else "schema" if ext in SCHEMA_EXT
            else "config" if name in CONFIG_NAMES
            else None
        )  # fmt: skip
        if group is None:
            continue
        try:
            info = os.lstat(root / rel)
        except OSError:
            continue
        # A symlink can point outside the project, so its target is never read.
        if not stat.S_ISREG(info.st_mode):
            continue
        files[group].append(rel)
        if group in ("code", "docs"):
            by_ext[ext] += 1
            size += info.st_size

    return {
        "scan_root": str(root),
        "total_files": len(files["code"]) + len(files["docs"]),
        "approx_tokens": size // 4,
        "files": files,
        "by_ext": dict(by_ext.most_common()),
        "skipped_sensitive": skipped_sensitive,
    }


def _git_files(root: Path) -> list[str]:
    """Tracked and untracked files minus .gitignore; empty when git cannot help."""
    # A scanned repo's own git config can name programs to run, so those are switched off.
    cmd = [
        "git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
        "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
    ]  # fmt: skip
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if done.returncode != 0:
        return []
    return list({os.fsdecode(p) for p in done.stdout.split(b"\0") if p})


def _walk_files(root: Path) -> list[str]:
    found: list[str] = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        base = Path(folder).relative_to(root)
        found.extend((base / n).as_posix() for n in names)
    return found


def summarize_detect(result: dict[str, Any]) -> str:
    code, docs = len(result["files"]["code"]), len(result["files"]["docs"])
    lines = [f"Corpus: {code} code + {docs} doc files (~{result['approx_tokens']:,} tokens raw)"]
    if result["by_ext"]:
        lines.append("  top: " + ", ".join(f"{k} {v}" for k, v in list(result["by_ext"].items())[:6]))
    if result["skipped_sensitive"]:
        lines.append(f"  skipped sensitive: {result['skipped_sensitive']}")
    return "\n".join(lines)


def write_detect(result: dict[str, Any], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
