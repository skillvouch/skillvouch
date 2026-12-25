from __future__ import annotations
import re
from dataclasses import dataclass
from pathlib import Path

BLOCKED_DIRS = {"node_modules", ".npm", "dist-bin"}
BLOCKED_EXTENSIONS = {".exe", ".dll", ".so", ".dylib", ".bat", ".ps1", ".msi", ".dmg"}
BLOCKED_HOSTS = ("surge.sh", "ngrok.io", "trycloudflare.com", "pastebin.com")
SUSPICIOUS_PATTERNS = [
    ("pipe_to_shell", re.compile(r"(curl|wget)\s+[^\n|]+\|\s*(sh|bash|zsh|powershell)", re.I)),
    ("dynamic_js_eval", re.compile(r"\b(runInThisContext|eval\s*\(|new\s+Function\s*\()", re.I)),
    ("encoded_powershell", re.compile(r"powershell[^\n]+(-enc|-EncodedCommand)", re.I)),
    ("long_base64_blob", re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")),
]

@dataclass
class Finding:
    severity: str
    rule: str
    path: str
    message: str

def scan_skill_directory(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    if not (root / "SKILL.md").is_file():
        return [Finding("ERROR", "missing_skill_md", str(root), "SKILL.md not found at root.")]
    for item in root.rglob("*"):
        rel = item.relative_to(root).as_posix()
        if item.is_dir() and item.name in BLOCKED_DIRS:
            findings.append(Finding("ERROR", "bundled_dependencies", rel, f"Blocked dir: {item.name}"))
            continue
        if not item.is_file():
            continue
        if item.suffix.lower() in BLOCKED_EXTENSIONS:
            findings.append(Finding("ERROR", "blocked_binary", rel, f"Blocked binary: {item.suffix}"))
            continue
        try:
            text = item.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for host in BLOCKED_HOSTS:
            if host in text.lower():
                findings.append(Finding("ERROR", "untrusted_host", rel, f"Blocked host: {host}"))
        for rule_name, pattern in SUSPICIOUS_PATTERNS:
            if pattern.search(text):
                findings.append(Finding("ERROR", rule_name, rel, f"Matched rule: {rule_name}"))
    return findings
