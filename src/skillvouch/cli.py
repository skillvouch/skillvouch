from __future__ import annotations
import json, re, shutil, subprocess, tempfile
from pathlib import Path
import typer, yaml
from rich.console import Console
from rich.table import Table
from skillvouch.frontmatter import detect_trigger_collisions, parse_skill_frontmatter
from skillvouch.hashing import compute_tree_sha256
from skillvouch.scanner import scan_skill_directory

app = typer.Typer(help="SkillVouch: Commit-pinned auditing and installation for AI Agent Skills.")
console = Console()
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
AGENT_DIRS = {
    "claude": Path.home() / ".claude" / "skills",
    "gemini": Path.home() / ".gemini" / "skills",
    "cursor": Path.home() / ".cursor" / "skills",
    "codex": Path.home() / ".codex" / "skills",
    "agents": Path.home() / ".agents" / "skills",
}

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

@app.command()
def audit(skill_dir: Path = typer.Argument(..., exists=True, file_okay=False)) -> None:
    findings = scan_skill_directory(skill_dir)
    tree_hash = compute_tree_sha256(skill_dir)
    meta = parse_skill_frontmatter(skill_dir)
    table = Table(title=f"SkillVouch Audit: {meta.name}")
    table.add_column("Metric"); table.add_column("Value")
    table.add_row("Frontmatter Tokens", str(meta.frontmatter_tokens))
    table.add_row("Tree SHA-256", tree_hash)
    table.add_row("Findings", str(len(findings)))
    console.print(table)
    for f in findings:
        console.print(f"[red][{f.severity}][/red] {f.rule} ({f.path}): {f.message}")
    if any(f.severity == "ERROR" for f in findings):
        raise typer.Exit(code=1)
    console.print("[green]PASS[/green]")

@app.command("audit-registry")
def audit_registry(registry_dir: Path = typer.Option(Path("registry"), exists=True), pack_token_cap: int = 1500) -> None:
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
                    errors.append(f"{skill_id}: [{f.rule}] {f.path} - {f.message}")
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
def install(pointer_file: Path = typer.Argument(..., exists=True), agent: str = "agents") -> None:
    if agent not in AGENT_DIRS:
        raise typer.BadParameter(f"Unknown agent '{agent}'")
    data = yaml.safe_load(pointer_file.read_text(encoding="utf-8"))
    src = data["source"]
    with tempfile.TemporaryDirectory() as tmp:
        target = _fetch_pinned_repo(src["repo"], src["commit_sha"], src.get("path", "."), Path(tmp))
        actual_hash = compute_tree_sha256(target)
        if src.get("tree_sha256") and actual_hash != src["tree_sha256"]:
            raise typer.Exit(code=1)
        if scan_skill_directory(target):
            raise typer.Exit(code=1)
        dest = AGENT_DIRS[agent] / data["name"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(target, dest, ignore=shutil.ignore_patterns(".git"))
    lock_path = Path("skillvouch.lock")
    lock_data = json.loads(lock_path.read_text()) if lock_path.exists() else {"skills": {}}
    lock_data["skills"][data["id"]] = {"repo": src["repo"], "commit_sha": src["commit_sha"], "tree_sha256": actual_hash, "installed_to": str(dest)}
    lock_path.write_text(json.dumps(lock_data, indent=2) + "\n")
    console.print(f"[green]Installed {data['id']} -> {dest}[/green]")
