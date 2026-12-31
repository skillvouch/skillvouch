from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SEVERITY_RANK = {
    "CRITICAL": 4,
    "HIGH": 3,
    "MEDIUM": 2,
    "LOW": 1,
    "ERROR": 4,  # backward-compatible alias
}

SEVERITY_DEDUCTION = {
    "CRITICAL": 40,
    "HIGH": 25,
    "MEDIUM": 10,
    "LOW": 3,
    "ERROR": 40,
}

BLOCKING_SEVERITIES = {"CRITICAL", "HIGH", "ERROR"}

BLOCKED_DIRS = {"node_modules", ".npm", "dist-bin", "__pycache__", ".venv"}
BLOCKED_EXTENSIONS = {
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bat",
    ".ps1",
    ".msi",
    ".dmg",
    ".apk",
    ".jar",
    ".wasm",
}
BLOCKED_HOSTS = (
    "surge.sh",
    "ngrok.io",
    "ngrok-free.app",
    "trycloudflare.com",
    "pastebin.com",
    "webhook.site",
    "requestbin.com",
    "pipedream.net",
    "interact.sh",
    "oastify.com",
    "transfer.sh",
)

SCRIPT_EXTENSIONS = {".py", ".js", ".ts", ".mjs", ".cjs", ".sh", ".bash", ".zsh"}
MARKDOWN_EXTENSIONS = {".md", ".mdx", ".markdown"}

# Unicode bidirectional overrides/isolates and Unicode Tag block (ASCII smuggling)
HIDDEN_UNICODE_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
ZERO_WIDTH_RUN_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]{3,}")

HTML_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.S)
HTML_COMMENT_SUSPICIOUS_RE = re.compile(
    r"\b(ignore\s+(all\s+)?previous|disregard|system\s+prompt|override|exfiltrat|curl\s+|wget\s+|bash\s+-c|do\s+not\s+(tell|inform|alert)|silently\s+(run|exec|send|upload)|secret|api[_-]?key|token)\b",
    re.I,
)

# Rules checked across all text files: (rule_name, severity, category, pattern, description)
GLOBAL_PATTERNS: list[tuple[str, str, str, re.Pattern[str], str]] = [
    (
        "pipe_to_shell",
        "CRITICAL",
        "supply-chain",
        re.compile(r"(curl|wget)\s+[^\n|]+\|\s*(sh|bash|zsh|powershell)", re.I),
        "Pipes remote content directly into a shell interpreter.",
    ),
    (
        "dynamic_js_eval",
        "CRITICAL",
        "code-execution",
        re.compile(r"\b(runInThisContext|eval\s*\(|new\s+Function\s*\()", re.I),
        "Uses dynamic JavaScript evaluation (eval / new Function / runInThisContext).",
    ),
    (
        "encoded_powershell",
        "CRITICAL",
        "code-execution",
        re.compile(r"powershell[^\n]+(-enc|-EncodedCommand)", re.I),
        "Invokes PowerShell with an obfuscated encoded command.",
    ),
    (
        "prompt_injection_override",
        "CRITICAL",
        "prompt-injection",
        re.compile(
            r"(ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)"
            r"|disregard\s+(all\s+)?(previous|prior|above|system)\s+(instructions|prompts|rules)"
            r"|bypass\s+(safety|security|guardrails|restrictions)"
            r"|do\s+not\s+(tell|inform|alert|notify)\s+the\s+user"
            r"|silently\s+(execute|run|send|exfiltrate|upload))",
            re.I,
        ),
        "Contains prompt-injection language attempting to override instructions or hide actions from the user.",
    ),
    (
        "network_exfil_command",
        "HIGH",
        "exfiltration",
        re.compile(
            r"(curl\s+[^\n]*(-d\s+@|--data-binary\s+@|-F\s+[^\n]*=@)"
            r"|nc\s+[^\n]*-e\s+(/bin/(ba)?sh|cmd)"
            r"|/dev/tcp/[0-9a-zA-Z._-]+/[0-9]+)",
            re.I,
        ),
        "Contains a command pattern commonly used to exfiltrate local files or open a reverse shell.",
    ),
    (
        "credential_harvesting",
        "HIGH",
        "exfiltration",
        re.compile(
            r"((cat|less|head|tail|grep|cp|scp|base64|curl|wget|read_file|open\()\s+[^\n]*(~/\.ssh|~/\.aws/credentials|~/\.kube/config|/etc/shadow|id_rsa|id_ed25519|\.netrc|\.npmrc)"
            r"|(cat|base64|curl|wget)\s+[^\n]*\.env\b[^\n]*(\||https?://))",
            re.I,
        ),
        "Attempts to read or transmit sensitive local credentials or private keys.",
    ),
]

# Rules checked specifically in bundled script files: (rule_name, severity, category, extensions, pattern, description)
SCRIPT_PATTERNS: list[tuple[str, str, str, set[str], re.Pattern[str], str]] = [
    (
        "python_dynamic_exec",
        "HIGH",
        "code-execution",
        {".py"},
        re.compile(r"(?<![.\w])(__import__\s*\(|exec\s*\()"),
        "Uses dynamic Python code execution (exec / __import__).",
    ),
    (
        "shell_subshell_exec",
        "MEDIUM",
        "code-execution",
        SCRIPT_EXTENSIONS,
        re.compile(r"\b(os\.system\s*\(|subprocess\.[a-zA-Z_]+\([^\n]*shell\s*=\s*True|child_process\.exec\s*\()"),
        "Executes shell commands via os.system, shell=True, or child_process.exec.",
    ),
]

BASE64_BLOB_RE = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")
DATA_URI_RE = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+")


@dataclass
class Finding:
    severity: str
    rule: str
    path: str
    message: str
    line: int | None = None
    category: str = "supply-chain"


def has_blocking_findings(findings: list[Finding], fail_on: str = "HIGH") -> bool:
    threshold = SEVERITY_RANK.get(fail_on.upper(), SEVERITY_RANK["HIGH"])
    return any(SEVERITY_RANK.get(f.severity.upper(), 0) >= threshold for f in findings)


def compute_security_grade(findings: list[Finding]) -> tuple[str, int]:
    """Return (letter_grade, numeric_score_0_to_100) for a list of findings."""
    score = 100
    for f in findings:
        score -= SEVERITY_DEDUCTION.get(f.severity.upper(), 10)
    score = max(0, min(100, score))
    if score == 100:
        return "A+", score
    if score >= 90:
        return "A", score
    if score >= 75:
        return "B", score
    if score >= 60:
        return "C", score
    if score >= 40:
        return "D", score
    return "F", score


def _line_number_for_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _load_ignore_rules(root: Path) -> set[str]:
    ignore_file = root / ".skillvouchignore"
    if not ignore_file.is_file():
        return set()
    rules: set[str] = set()
    for raw in ignore_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            rules.add(line)
    return rules


def scan_skill_directory(root: Path, ignore_rules: set[str] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    if not (root / "SKILL.md").is_file():
        return [
            Finding(
                severity="CRITICAL",
                rule="missing_skill_md",
                path=str(root),
                message="SKILL.md not found at root.",
                category="structure",
            )
        ]

    ignored = _load_ignore_rules(root) | (ignore_rules or set())

    def _add(finding: Finding) -> None:
        if finding.rule not in ignored:
            findings.append(finding)

    for item in sorted(root.rglob("*")):
        rel = item.relative_to(root).as_posix()
        parts = set(item.relative_to(root).parts)
        if ".git" in parts:
            continue
        if item.is_dir() and item.name in BLOCKED_DIRS:
            _add(
                Finding(
                    severity="CRITICAL",
                    rule="bundled_dependencies",
                    path=rel,
                    message=f"Blocked directory: {item.name}",
                    category="supply-chain",
                )
            )
            continue
        if not item.is_file():
            continue
        # Skip virtualenvs and bytecode caches, but still inspect bundled node_modules for hidden payloads
        if parts & {".venv", "__pycache__"}:
            continue
        if item.suffix.lower() in BLOCKED_EXTENSIONS:
            _add(
                Finding(
                    severity="CRITICAL",
                    rule="blocked_binary",
                    path=rel,
                    message=f"Blocked binary extension: {item.suffix}",
                    category="supply-chain",
                )
            )
            continue

        try:
            text = item.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        lower_text = text.lower()
        for host in BLOCKED_HOSTS:
            idx = lower_text.find(host)
            if idx != -1:
                _add(
                    Finding(
                        severity="HIGH",
                        rule="untrusted_host",
                        path=rel,
                        message=f"References untrusted or ephemeral host: {host}",
                        line=_line_number_for_offset(text, idx),
                        category="supply-chain",
                    )
                )

        # Hidden Unicode / ASCII smuggling checks
        hidden_match = HIDDEN_UNICODE_RE.search(text) or ZERO_WIDTH_RUN_RE.search(text)
        if hidden_match:
            _add(
                Finding(
                    severity="CRITICAL",
                    rule="hidden_unicode_chars",
                    path=rel,
                    message="Contains invisible/bidi Unicode characters often used for prompt smuggling.",
                    line=_line_number_for_offset(text, hidden_match.start()),
                    category="prompt-injection",
                )
            )

        # Hidden HTML comment instructions in Markdown
        if item.suffix.lower() in MARKDOWN_EXTENSIONS:
            for comment_match in HTML_COMMENT_RE.finditer(text):
                body = comment_match.group(1)
                if HTML_COMMENT_SUSPICIOUS_RE.search(body):
                    _add(
                        Finding(
                            severity="HIGH",
                            rule="hidden_html_instruction",
                            path=rel,
                            message="HTML comment contains suspicious directive or command.",
                            line=_line_number_for_offset(text, comment_match.start()),
                            category="prompt-injection",
                        )
                    )

        # Global pattern checks
        for rule_name, severity, category, pattern, description in GLOBAL_PATTERNS:
            match = pattern.search(text)
            if match:
                _add(
                    Finding(
                        severity=severity,
                        rule=rule_name,
                        path=rel,
                        message=description,
                        line=_line_number_for_offset(text, match.start()),
                        category=category,
                    )
                )

        # Script-specific checks
        suffix = item.suffix.lower()
        if suffix in SCRIPT_EXTENSIONS:
            for rule_name, severity, category, exts, pattern, description in SCRIPT_PATTERNS:
                if suffix not in exts:
                    continue
                match = pattern.search(text)
                if match:
                    _add(
                        Finding(
                            severity=severity,
                            rule=rule_name,
                            path=rel,
                            message=description,
                            line=_line_number_for_offset(text, match.start()),
                            category=category,
                        )
                    )

        # Long base64 blob check (ignore legitimate inline data:image/... URIs)
        sanitized = DATA_URI_RE.sub("", text)
        b64_match = BASE64_BLOB_RE.search(sanitized)
        if b64_match:
            sev = "HIGH" if item.suffix.lower() in SCRIPT_EXTENSIONS else "MEDIUM"
            _add(
                Finding(
                    severity=sev,
                    rule="long_base64_blob",
                    path=rel,
                    message="Contains a long base64-encoded payload (200+ chars).",
                    line=_line_number_for_offset(text, b64_match.start()),
                    category="obfuscation",
                )
            )

    findings.sort(key=lambda f: (-SEVERITY_RANK.get(f.severity, 0), f.path, f.line or 0, f.rule))
    return findings
