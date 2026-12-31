from __future__ import annotations

from dataclasses import asdict
import json
from typing import Any
from urllib.parse import quote

from skillvouch.scanner import Finding, compute_security_grade

SARIF_LEVEL = {
    "CRITICAL": "error",
    "HIGH": "error",
    "ERROR": "error",
    "MEDIUM": "warning",
    "LOW": "note",
}

GRADE_COLOR = {
    "A+": "brightgreen",
    "A": "green",
    "B": "yellowgreen",
    "C": "yellow",
    "D": "orange",
    "F": "red",
}


def format_audit_json(
    name: str,
    tree_sha256: str,
    frontmatter_tokens: int,
    body_tokens: int,
    findings: list[Finding],
    source: str | None = None,
) -> str:
    grade, score = compute_security_grade(findings)
    payload: dict[str, Any] = {
        "skill": name,
        "source": source,
        "grade": grade,
        "score": score,
        "frontmatter_tokens": frontmatter_tokens,
        "body_tokens": body_tokens,
        "tree_sha256": tree_sha256,
        "findings": [asdict(f) for f in findings],
    }
    return json.dumps(payload, indent=2)


def format_audit_sarif(
    findings: list[Finding],
    tool_version: str = "0.2.0",
) -> str:
    rules_seen: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []

    for f in findings:
        if f.rule not in rules_seen:
            rules_seen[f.rule] = {
                "id": f.rule,
                "name": f.rule,
                "shortDescription": {"text": f.message},
                "properties": {"category": f.category, "severity": f.severity},
            }
        location: dict[str, Any] = {
            "physicalLocation": {
                "artifactLocation": {"uri": f.path},
            }
        }
        if f.line is not None:
            location["physicalLocation"]["region"] = {"startLine": f.line}
        results.append(
            {
                "ruleId": f.rule,
                "level": SARIF_LEVEL.get(f.severity.upper(), "warning"),
                "message": {"text": f.message},
                "locations": [location],
            }
        )

    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "SkillVouch",
                        "version": tool_version,
                        "informationUri": "https://github.com/skillvouch/skillvouch",
                        "rules": list(rules_seen.values()),
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)


def format_audit_markdown(
    name: str,
    tree_sha256: str,
    frontmatter_tokens: int,
    body_tokens: int,
    findings: list[Finding],
) -> str:
    grade, score = compute_security_grade(findings)
    lines = [
        f"## SkillVouch Audit: `{name}`",
        "",
        f"- **Security Grade:** **{grade}** ({score}/100)",
        f"- **Frontmatter Tokens:** `{frontmatter_tokens}` (always loaded in context)",
        f"- **Body Tokens:** `{body_tokens}` (loaded on trigger)",
        f"- **Tree SHA-256:** `{tree_sha256[:16]}`",
        f"- **Findings:** `{len(findings)}`",
        "",
    ]
    if findings:
        lines.append("| Severity | Rule | File | Line | Details |")
        lines.append("| :--- | :--- | :--- | ---: | :--- |")
        for f in findings:
            line_str = str(f.line) if f.line is not None else "-"
            lines.append(f"| `{f.severity}` | `{f.rule}` | `{f.path}` | {line_str} | {f.message} |")
    else:
        lines.append("No security issues found.")
    return "\n".join(lines) + "\n"


def format_badge_markdown(
    name: str,
    frontmatter_tokens: int,
    findings: list[Finding],
) -> str:
    grade, _ = compute_security_grade(findings)
    color = GRADE_COLOR.get(grade, "blue")
    message = quote(f"{grade} | {frontmatter_tokens} tokens", safe="")
    url = f"https://img.shields.io/badge/SkillVouch-{message}-{color}?logo=shield"
    return f"[![SkillVouch: {name}]({url})](https://github.com/skillvouch/skillvouch)"
