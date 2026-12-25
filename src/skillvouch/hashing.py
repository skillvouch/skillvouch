from __future__ import annotations
import hashlib
from pathlib import Path

IGNORED_DIRS = {".git", "__pycache__", ".venv"}

def compute_tree_sha256(root: Path) -> str:
    hasher = hashlib.sha256()
    files = sorted(
        p for p in root.rglob("*")
        if p.is_file() and not any(part in IGNORED_DIRS for part in p.parts)
    )
    for file_path in files:
        rel = file_path.relative_to(root).as_posix()
        hasher.update(rel.encode("utf-8") + b"\x00" + file_path.read_bytes() + b"\x00")
    return hasher.hexdigest()
