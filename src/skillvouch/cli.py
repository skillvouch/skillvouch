from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlparse
import urllib.request
import yaml
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from skillvouch.frontmatter import (
    SkillMeta,
    analyze_trigger_collisions,
    detect_trigger_collisions,
    parse_skill_frontmatter,
)
from skillvouch.hashing import compute_tree_sha256
from skillvouch.reporting import (
    format_audit_json,
    format_audit_markdown,
    format_audit_sarif,
    format_badge_markdown,
)
from skillvouch.scanner import (
    Finding,
    compute_security_grade,
    has_blocking_findings,
    scan_skill_directory,
)

app = typer.Typer(
    help="SkillVouch: Security auditor, context profiler, and commit-pinned registry for AI Agent Skills (SKILL.md).",
    no_args_is_help=True,
)
console = Console()

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
DEFAULT_REGISTRY = "https://raw.githubusercontent.com/skillvouch/skillvouch/main/registry"
AGENT_DIRS = {
    "claude": Path.home() / ".claude" / "skills",
    "gemini": Path.home() / ".gemini" / "skills",
    "cursor": Path.home() / ".cursor" / "skills",
    "codex": Path.home() / ".codex" / "skills",
    "agents": Path.home() / ".agents" / "skills",
}
PROJECT_AGENT_DIRS = (
    ("project:agents", Path(".agents/skills")),
    ("project:claude", Path(".claude/skills")),
    ("project:gemini", Path(".gemini/skills")),
    ("project:cursor", Path(".cursor/skills")),
    ("project:codex", Path(".codex/skills")),
)

SEVERITY_STYLE = {
    "CRITICAL": "bold red",
    "HIGH": "red",
    "ERROR": "bold red",
    "MEDIUM": "yellow",
    "LOW": "cyan",
}

GRADE_STYLE = {
    "A+": "bold green",
    "A": "green",
    "B": "yellow",
    "C": "dark_orange",
    "D": "red",
    "F": "bold red",
}


def _fetch_text(url: str) -> str:
    with urllib.request.urlopen(url, timeout=15) as resp:
        return resp.read().decode("utf-8")


def _parse_github_target(target: str) -> tuple[str, str | None, str]:
    """Parse a GitHub repo or /tree/<ref>/<subpath> URL into (repo_url, ref, subpath)."""
    parsed = urlparse(target.rstrip("/"))
    if parsed.scheme not in {"https", "http"} or parsed.netloc.lower() != "github.com":
        raise ValueError(f"Only https://github.com/ URLs are supported: {target}")
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise ValueError(f"Invalid GitHub repository URL: {target}")
    owner, repo = parts[0], parts[1].removesuffix(".git")
    repo_url = f"https://github.com/{owner}/{repo}"
    ref: str | None = None
    subpath = "."
    if len(parts) >= 4 and parts[2] == "tree":
        ref = parts[3]
        if len(parts) > 4:
            subpath = "/".join(parts[4:])
    return repo_url, ref, subpath


def _resolve_remote_ref(repo_url: str, ref: str | None = None) -> str:
    if ref and SHA_RE.match(ref):
        return ref
    query = ref or "HEAD"
    out = subprocess.check_output(["git", "ls-remote", repo_url, query], text=True).strip()
    if not out:
        raise ValueError(f"Could not resolve ref '{query}' in {repo_url}")
    return out.splitlines()[0].split()[0]


def _fetch_pinned_repo(repo_url: str, commit_sha: str, subpath: str, dest: Path) -> Path:
    if not repo_url.startswith("https://github.com/"):
        raise ValueError(f"Only https://github.com/ repos allowed: {repo_url}")
    if not SHA_RE.match(commit_sha):
        raise ValueError(f"Invalid 40-char commit_sha: {commit_sha}")
    subprocess.run(["git", "init", "-q", str(dest)], check=True)
    subprocess.run(["git", "-C", str(dest), "remote", "add", "origin", repo_url], check=True)
    subprocess.run(["git", "-C", str(dest), "fetch", "--depth", "1", "origin", commit_sha], check=True)
    subprocess.run(["git", "-C", str(dest), "checkout", "-q", "FETCH_HEAD"], check=True)
    target = (dest / subpath).resolve()
    if not target.is_dir():
        raise ValueError(f"Subpath '{subpath}' not found in {repo_url}@{commit_sha}")
    return target


def _install_pointer_data(data: dict, agent: str, lock_path: Path = Path("skillvouch.lock")) -> None:
    src = data["source"]
    with tempfile.TemporaryDirectory() as tmp:
        target = _fetch_pinned_repo(src["repo"], src["commit_sha"], src.get("path", "."), Path(tmp))
        actual_hash = compute_tree_sha256(target)
        if src.get("tree_sha256") and actual_hash != src["tree_sha256"]:
            raise RuntimeError(f"{data['id']}: tree_sha256 mismatch")
        findings = scan_skill_directory(target)
        if has_blocking_findings(findings):
            raise RuntimeError(f"{data['id']}: failed security scan")
        dest = AGENT_DIRS[agent] / data["name"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(target, dest, ignore=shutil.ignore_patterns(".git"))
    lock_data = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.exists() else {"skills": {}}
    lock_data["skills"][data["id"]] = {
        "name": data["name"],
        "repo": src["repo"],
        "path": src.get("path", "."),
        "commit_sha": src["commit_sha"],
        "tree_sha256": actual_hash,
        "agent": agent,
        "installed_to": str(dest),
    }
    lock_path.write_text(json.dumps(lock_data, indent=2) + "\n", encoding="utf-8")
    console.print(f"[green]Installed {data['id']} -> {dest}[/green]")


def _discover_installed_skills(extra_paths: list[Path] | None = None) -> list[tuple[str, Path]]:
    """Find all skill directories containing SKILL.md across agent and project locations."""
    roots: list[tuple[str, Path]] = []
    if extra_paths:
        for p in extra_paths:
            roots.append((f"custom:{p.name}", p))
    else:
        for agent_name, agent_dir in AGENT_DIRS.items():
            roots.append((agent_name, agent_dir))
        for label, rel_dir in PROJECT_AGENT_DIRS:
            roots.append((label, Path.cwd() / rel_dir))

    discovered: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for source_label, root in roots:
        if not root.is_dir():
            continue
        if (root / "SKILL.md").is_file():
            resolved = root.resolve()
            if resolved not in seen:
                seen.add(resolved)
                discovered.append((source_label, resolved))
            continue
        for child in sorted(root.iterdir()):
            if child.is_dir() and (child / "SKILL.md").is_file():
                resolved = child.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    discovered.append((source_label, resolved))
    return discovered


def _run_audit_on_dir(
    skill_dir: Path,
    source_label: str,
    fmt: str,
    output: Path | None,
    fail_on: str,
    badge: bool,
) -> None:
    findings = scan_skill_directory(skill_dir)
    tree_hash = compute_tree_sha256(skill_dir)
    try:
        meta = parse_skill_frontmatter(skill_dir)
        skill_name = meta.name
        fm_tokens = meta.frontmatter_tokens
        body_tokens = meta.body_tokens
    except ValueError as exc:
        skill_name = skill_dir.name
        fm_tokens = 0
        body_tokens = 0
        findings.append(
            Finding(
                severity="HIGH",
                rule="invalid_frontmatter",
                path="SKILL.md",
                message=str(exc),
                category="structure",
            )
        )

    grade, score = compute_security_grade(findings)
    fmt_lower = fmt.lower()

    if fmt_lower == "json":
        rendered = format_audit_json(skill_name, tree_hash, fm_tokens, body_tokens, findings, source=source_label)
        if output:
            output.write_text(rendered + "\n", encoding="utf-8")
        else:
            typer.echo(rendered)
    elif fmt_lower == "sarif":
        rendered = format_audit_sarif(findings)
        if output:
            output.write_text(rendered + "\n", encoding="utf-8")
        else:
            typer.echo(rendered)
    elif fmt_lower == "markdown":
        rendered = format_audit_markdown(skill_name, tree_hash, fm_tokens, body_tokens, findings)
        if output:
            output.write_text(rendered, encoding="utf-8")
        else:
            typer.echo(rendered)
    else:
        g_style = GRADE_STYLE.get(grade, "white")
        table = Table(title=f"SkillVouch Audit: {skill_name}")
        table.add_column("Metric", style="bold")
        table.add_column("Value")
        table.add_row("Source", source_label)
        table.add_row("Security Grade", f"[{g_style}]{grade} ({score}/100)[/{g_style}]")
        table.add_row("Frontmatter Tokens", f"{fm_tokens} (permanent context tax)")
        table.add_row("Body Tokens", f"{body_tokens} (loaded on trigger)")
        table.add_row("Tree SHA-256", tree_hash)
        table.add_row("Findings", str(len(findings)))
        console.print(table)
        for f in findings:
            style = SEVERITY_STYLE.get(f.severity.upper(), "white")
            loc = f"{f.path}:{f.line}" if f.line is not None else f.path
            console.print(f"[{style}][{f.severity}][/{style}] {f.rule} ({loc}): {f.message}")
        if badge:
            console.print("\n[bold]README Badge:[/bold]")
            console.print(format_badge_markdown(skill_name, fm_tokens, findings))

    if has_blocking_findings(findings, fail_on=fail_on):
        raise typer.Exit(code=1)
    if fmt_lower == "table":
        console.print("[green]PASS[/green]")


@app.command()
def audit(
    target: str = typer.Argument(..., help="Local skill folder path OR GitHub URL (https://github.com/owner/repo)"),
    path: str = typer.Option(".", "--path", help="Subpath inside a GitHub repo (overrides URL subpath if set)"),
    ref: str | None = typer.Option(None, "--ref", help="Git ref or 40-char commit SHA for remote GitHub audits"),
    fmt: str = typer.Option("table", "--format", "-f", help="Output format: table, json, sarif, or markdown"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write report to a file (useful for SARIF/JSON)"),
    fail_on: str = typer.Option("HIGH", "--fail-on", help="Minimum severity to fail with exit code 1: CRITICAL, HIGH, MEDIUM, LOW"),
    badge: bool = typer.Option(False, "--badge", help="Print a Shields.io README badge snippet"),
) -> None:
    """Audit a local skill folder or a remote GitHub skill repository before installing it."""
    if fmt.lower() not in {"table", "json", "sarif", "markdown"}:
        raise typer.BadParameter("Format must be one of: table, json, sarif, markdown")

    if target.startswith(("https://github.com/", "http://github.com/")):
        repo_url, url_ref, url_subpath = _parse_github_target(target)
        effective_ref = ref or url_ref
        effective_path = path if path != "." else url_subpath
        sha = _resolve_remote_ref(repo_url, effective_ref)
        with tempfile.TemporaryDirectory() as tmp:
            fetched = _fetch_pinned_repo(repo_url, sha, effective_path, Path(tmp))
            _run_audit_on_dir(fetched, f"{repo_url}@{sha[:10]} ({effective_path})", fmt, output, fail_on, badge)
        return

    skill_dir = Path(target)
    if not skill_dir.is_dir():
        raise typer.BadParameter(f"Directory not found: {target}")
    _run_audit_on_dir(skill_dir, str(skill_dir), fmt, output, fail_on, badge)


@app.command()
def doctor(
    paths: list[Path] | None = typer.Option(None, "--path", "-p", help="Specific skill root(s) to scan instead of default agent folders"),
    fmt: str = typer.Option("table", "--format", "-f", help="Output format: table, json, or markdown"),
    strict: bool = typer.Option(False, "--strict", help="Exit with code 1 if any CRITICAL or HIGH findings are detected"),
    collision_threshold: float = typer.Option(0.45, "--collision-threshold", help="Jaccard threshold for trigger overlap warnings"),
) -> None:
    """Scan all locally installed AI agent skills for security risks, context token bloat, and trigger collisions."""
    if fmt.lower() not in {"table", "json", "markdown"}:
        raise typer.BadParameter("Format must be one of: table, json, markdown")

    discovered = _discover_installed_skills(paths)
    results: list[dict] = []
    metas: list[SkillMeta] = []
    all_findings: list[Finding] = []
    total_fm_tokens = 0
    total_body_tokens = 0

    for source_label, skill_dir in discovered:
        findings = scan_skill_directory(skill_dir)
        try:
            meta = parse_skill_frontmatter(skill_dir)
            metas.append(meta)
            skill_name = meta.name
            fm_tokens = meta.frontmatter_tokens
            body_tokens = meta.body_tokens
        except ValueError as exc:
            skill_name = skill_dir.name
            fm_tokens = 0
            body_tokens = 0
            findings.append(
                Finding(
                    severity="HIGH",
                    rule="invalid_frontmatter",
                    path="SKILL.md",
                    message=str(exc),
                    category="structure",
                )
            )

        grade, score = compute_security_grade(findings)
        total_fm_tokens += fm_tokens
        total_body_tokens += body_tokens
        all_findings.extend(findings)
        results.append(
            {
                "agent": source_label,
                "name": skill_name,
                "path": str(skill_dir),
                "grade": grade,
                "score": score,
                "frontmatter_tokens": fm_tokens,
                "body_tokens": body_tokens,
                "findings": [
                    {
                        "severity": f.severity,
                        "rule": f.rule,
                        "path": f.path,
                        "line": f.line,
                        "message": f.message,
                    }
                    for f in findings
                ],
            }
        )

    collisions = analyze_trigger_collisions(metas, threshold=collision_threshold)
    overall_grade, overall_score = compute_security_grade(all_findings)
    critical_count = sum(1 for f in all_findings if f.severity in {"CRITICAL", "ERROR"})
    high_count = sum(1 for f in all_findings if f.severity == "HIGH")
    medium_count = sum(1 for f in all_findings if f.severity == "MEDIUM")

    if fmt.lower() == "json":
        payload = {
            "skills_scanned": len(results),
            "overall_grade": overall_grade,
            "overall_score": overall_score,
            "total_frontmatter_tokens": total_fm_tokens,
            "total_body_tokens": total_body_tokens,
            "findings_summary": {
                "critical": critical_count,
                "high": high_count,
                "medium": medium_count,
                "total": len(all_findings),
            },
            "trigger_collisions": [
                {
                    "skill_a": c.skill_a,
                    "skill_b": c.skill_b,
                    "similarity": round(c.similarity, 3),
                    "shared_terms": c.shared_terms,
                }
                for c in collisions
            ],
            "skills": results,
        }
        typer.echo(json.dumps(payload, indent=2))
    elif fmt.lower() == "markdown":
        lines = [
            "# SkillVouch Doctor Report",
            "",
            f"- **Skills Scanned:** {len(results)}",
            f"- **Overall Security Grade:** **{overall_grade}** ({overall_score}/100)",
            f"- **Permanent Context Tax:** **{total_fm_tokens}** frontmatter tokens / prompt",
            f"- **Findings:** {critical_count} critical, {high_count} high, {medium_count} medium",
            f"- **Trigger Collisions:** {len(collisions)}",
            "",
        ]
        if results:
            lines.append("| Agent | Skill | Grade | Frontmatter Tokens | Findings |")
            lines.append("| :--- | :--- | :---: | ---: | ---: |")
            for r in results:
                lines.append(
                    f"| `{r['agent']}` | `{r['name']}` | **{r['grade']}** | {r['frontmatter_tokens']} | {len(r['findings'])} |"
                )
        if collisions:
            lines.append("\n## Trigger Collisions\n")
            for c in collisions:
                lines.append(f"- {c.format_message()}")
        typer.echo("\n".join(lines))
    else:
        if not results:
            console.print(
                Panel(
                    "No installed AI agent skills (`SKILL.md`) were found in standard locations.\n"
                    "Try installing a verified Domain Pack:\n"
                    "  [cyan]uvx skillvouch install pack/visual-engineering --agent agents[/cyan]",
                    title="SkillVouch Doctor",
                    border_style="blue",
                )
            )
            return

        g_style = GRADE_STYLE.get(overall_grade, "white")
        summary = (
            f"[bold]Overall Grade:[/bold] [{g_style}]{overall_grade} ({overall_score}/100)[/{g_style}]\n"
            f"[bold]Skills Scanned:[/bold] {len(results)}\n"
            f"[bold]Permanent Context Tax:[/bold] [bold]{total_fm_tokens:,}[/bold] tokens loaded on every prompt "
            f"({total_body_tokens:,} body tokens on demand)\n"
            f"[bold]Security Findings:[/bold] [bold red]{critical_count} critical[/bold red] · "
            f"[red]{high_count} high[/red] · [yellow]{medium_count} medium[/yellow]\n"
            f"[bold]Trigger Collisions:[/bold] {len(collisions)}"
        )
        console.print(Panel(summary, title="SkillVouch Doctor Scorecard", border_style="cyan"))

        table = Table(show_header=True, header_style="bold")
        table.add_column("Agent")
        table.add_column("Skill")
        table.add_column("Grade", justify="center")
        table.add_column("Tokens", justify="right")
        table.add_column("Issues", justify="right")
        table.add_column("Path", overflow="fold")
        for r in results:
            rs = GRADE_STYLE.get(r["grade"], "white")
            table.add_row(
                r["agent"],
                r["name"],
                f"[{rs}]{r['grade']}[/{rs}]",
                str(r["frontmatter_tokens"]),
                str(len(r["findings"])),
                r["path"],
            )
        console.print(table)

        for r in results:
            for f in r["findings"]:
                style = SEVERITY_STYLE.get(f["severity"].upper(), "white")
                loc = f"{f['path']}:{f['line']}" if f["line"] is not None else f["path"]
                console.print(f"[{style}][{f['severity']}][/{style}] {r['name']} -> {f['rule']} ({loc}): {f['message']}")

        if collisions:
            console.print("\n[bold yellow]Trigger Collisions Detected:[/bold yellow]")
            for c in collisions:
                console.print(f"  [yellow]![/yellow] {c.format_message()}")

    if strict and has_blocking_findings(all_findings):
        raise typer.Exit(code=1)


@app.command()
def verify(
    lockfile: Path = typer.Option(Path("skillvouch.lock"), "--lockfile", help="Path to skillvouch.lock"),
) -> None:
    """Verify every skill in skillvouch.lock matches its pinned tree_sha256 and passes security audit."""
    if not lockfile.is_file():
        console.print(f"[red]Lockfile not found: {lockfile}[/red]")
        raise typer.Exit(code=1)
    lock_data = json.loads(lockfile.read_text(encoding="utf-8"))
    skills = lock_data.get("skills", {})
    if not skills:
        console.print("[yellow]Lockfile has no skills recorded.[/yellow]")
        return

    errors: list[str] = []
    for sid, entry in skills.items():
        installed_dir = Path(entry["installed_to"])
        if not installed_dir.is_dir():
            errors.append(f"{sid}: missing directory {installed_dir}")
            continue
        actual_hash = compute_tree_sha256(installed_dir)
        expected_hash = entry.get("tree_sha256")
        if expected_hash and actual_hash != expected_hash:
            errors.append(f"{sid}: tree_sha256 drift (expected {expected_hash[:12]}, got {actual_hash[:12]})")
        findings = scan_skill_directory(installed_dir)
        if has_blocking_findings(findings):
            for f in findings:
                errors.append(f"{sid}: [{f.severity}] {f.rule} ({f.path}) - {f.message}")

    if errors:
        for err in errors:
            console.print(f"[red]FAIL:[/red] {err}")
        raise typer.Exit(code=1)
    console.print(f"[green]PASS: Verified {len(skills)} locked skill(s) in {lockfile}.[/green]")


@app.command()
def sync(
    lockfile: Path = typer.Option(Path("skillvouch.lock"), "--lockfile", help="Path to skillvouch.lock"),
    agent: str | None = typer.Option(None, "--agent", help="Override target agent for all synced skills"),
) -> None:
    """Install and verify every pinned skill recorded in skillvouch.lock."""
    if not lockfile.is_file():
        console.print(f"[red]Lockfile not found: {lockfile}[/red]")
        raise typer.Exit(code=1)
    if agent is not None and agent not in AGENT_DIRS:
        raise typer.BadParameter(f"Unknown agent '{agent}'")
    lock_data = json.loads(lockfile.read_text(encoding="utf-8"))
    skills = lock_data.get("skills", {})
    if not skills:
        console.print("[yellow]Lockfile has no skills to sync.[/yellow]")
        return

    for sid, entry in skills.items():
        target_agent = agent or entry.get("agent", "agents")
        if target_agent not in AGENT_DIRS:
            raise typer.BadParameter(f"Unknown agent '{target_agent}' for skill '{sid}'")
        pointer_data = {
            "id": sid,
            "name": entry.get("name") or Path(entry["installed_to"]).name,
            "source": {
                "repo": entry["repo"],
                "path": entry.get("path", "."),
                "commit_sha": entry["commit_sha"],
                "tree_sha256": entry.get("tree_sha256"),
            },
        }
        _install_pointer_data(pointer_data, target_agent, lock_path=lockfile)
    console.print(f"[green]Synced {len(skills)} pinned skill(s) from {lockfile}.[/green]")


@app.command("list")
def list_skills(
    lockfile: Path = typer.Option(Path("skillvouch.lock"), "--lockfile", help="Path to skillvouch.lock"),
    installed: bool = typer.Option(False, "--installed", help="List all skills discovered in local agent folders"),
) -> None:
    """List locked skills from skillvouch.lock or locally installed agent skills."""
    if installed:
        discovered = _discover_installed_skills()
        if not discovered:
            console.print("[yellow]No locally installed skills found.[/yellow]")
            return
        table = Table(title="Installed Agent Skills")
        table.add_column("Agent")
        table.add_column("Skill")
        table.add_column("Path")
        for label, skill_dir in discovered:
            table.add_row(label, skill_dir.name, str(skill_dir))
        console.print(table)
        return

    if not lockfile.is_file():
        console.print(f"[yellow]No lockfile found at {lockfile}. Pass --installed to scan local agent folders.[/yellow]")
        return
    lock_data = json.loads(lockfile.read_text(encoding="utf-8"))
    skills = lock_data.get("skills", {})
    table = Table(title=f"Locked Skills ({lockfile})")
    table.add_column("Skill ID")
    table.add_column("Commit SHA")
    table.add_column("Tree SHA-256")
    table.add_column("Installed To")
    for sid, entry in skills.items():
        table.add_row(
            sid,
            entry["commit_sha"][:10],
            (entry.get("tree_sha256") or "")[:12],
            entry["installed_to"],
        )
    console.print(table)


@app.command()
def pin(
    repo_url: str = typer.Argument(..., help="https://github.com/org/repo"),
    skill_id: str = typer.Option(..., "--id", help="e.g. visual/excalidraw-diagram"),
    pack: str = typer.Option(..., "--pack", help="e.g. visual-engineering"),
    path: str = typer.Option(".", "--path", help="Subpath inside repo"),
    license_id: str = typer.Option("MIT", "--license"),
    out: Path = typer.Option(..., "--out", help="Output YAML path"),
) -> None:
    """Resolve HEAD commit_sha, audit, compute tree_sha256, and write a pointer YAML."""
    sha = _resolve_remote_ref(repo_url, "HEAD")
    with tempfile.TemporaryDirectory() as tmp:
        target = _fetch_pinned_repo(repo_url, sha, path, Path(tmp))
        findings = scan_skill_directory(target)
        if has_blocking_findings(findings):
            for f in findings:
                style = SEVERITY_STYLE.get(f.severity.upper(), "red")
                console.print(f"[{style}][{f.severity}][/{style}] {f.rule}: {f.message}")
            raise typer.Exit(code=1)
        meta = parse_skill_frontmatter(target)
        tree_hash = compute_tree_sha256(target)
    manifest = {
        "schema_version": 1,
        "id": skill_id,
        "name": meta.name,
        "source": {"repo": repo_url, "path": path, "commit_sha": sha, "tree_sha256": tree_hash},
        "license": license_id,
        "packs": [pack],
        "agents": ["claude", "gemini", "cursor", "codex"],
        "audit": {"frontmatter_tokens": meta.frontmatter_tokens, "status": "verified"},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    console.print(f"[green]Pinned {skill_id} @ {sha[:10]} -> {out}[/green]")


@app.command("audit-registry")
def audit_registry(
    registry_dir: Path = typer.Option(Path("registry"), exists=True),
    pack_token_cap: int = 1500,
) -> None:
    """Verify every pointer YAML and Domain Pack in the registry."""
    skill_metas, errors = {}, []
    for pointer_file in sorted((registry_dir / "skills").rglob("*.yaml")):
        data = yaml.safe_load(pointer_file.read_text(encoding="utf-8"))
        skill_id, src = data["id"], data["source"]
        with tempfile.TemporaryDirectory() as tmp:
            try:
                target = _fetch_pinned_repo(src["repo"], src["commit_sha"], src.get("path", "."), Path(tmp))
                actual_hash = compute_tree_sha256(target)
                if src.get("tree_sha256") and actual_hash != src["tree_sha256"]:
                    errors.append(f"{skill_id}: tree_sha256 mismatch")
                for f in scan_skill_directory(target):
                    if has_blocking_findings([f]):
                        errors.append(f"{skill_id}: [{f.severity}] [{f.rule}] {f.path} - {f.message}")
                skill_metas[skill_id] = parse_skill_frontmatter(target)
            except Exception as exc:
                errors.append(f"{skill_id}: {exc}")
    for pack_file in sorted((registry_dir / "packs").glob("*.yaml")):
        pack = yaml.safe_load(pack_file.read_text(encoding="utf-8"))
        metas = [skill_metas[sid] for sid in pack.get("skills", []) if sid in skill_metas]
        if sum(m.frontmatter_tokens for m in metas) > pack_token_cap:
            errors.append(f"Pack {pack['id']}: token cap exceeded")
        errors.extend(f"Pack {pack['id']}: {c}" for c in detect_trigger_collisions(metas))
    if errors:
        for e in errors:
            console.print(f"[red]FAIL:[/red] {e}")
        raise typer.Exit(code=1)
    console.print(f"[green]PASS: Verified {len(skill_metas)} pinned skills.[/green]")


@app.command()
def install(
    target: str = typer.Argument(..., help="Local YAML, skill ID (visual/excalidraw-diagram), or pack/<name>"),
    agent: str = typer.Option("agents", help="claude, gemini, cursor, codex, or agents"),
    registry_url: str = typer.Option(DEFAULT_REGISTRY, help="Base raw URL for registry"),
) -> None:
    """Install a pinned skill or Domain Pack and update skillvouch.lock."""
    if agent not in AGENT_DIRS:
        raise typer.BadParameter(f"Unknown agent '{agent}'")
    local_path = Path(target)
    if local_path.is_file():
        _install_pointer_data(yaml.safe_load(local_path.read_text(encoding="utf-8")), agent)
        return
    if target.startswith("pack/"):
        pack_name = target.split("/", 1)[1]
        pack = yaml.safe_load(_fetch_text(f"{registry_url}/packs/{pack_name}.yaml"))
        for sid in pack.get("skills", []):
            data = yaml.safe_load(_fetch_text(f"{registry_url}/skills/{sid}.yaml"))
            _install_pointer_data(data, agent)
        return
    data = yaml.safe_load(_fetch_text(f"{registry_url}/skills/{target}.yaml"))
    _install_pointer_data(data, agent)
