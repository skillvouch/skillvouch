from __future__ import annotations
import json, re, shutil, subprocess, tempfile, urllib.request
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
DEFAULT_REGISTRY = "https://raw.githubusercontent.com/skillvouch/skillvouch/main/registry"
AGENT_DIRS = {
    "claude": Path.home() / ".claude" / "skills",
    "gemini": Path.home() / ".gemini" / "skills",
    "cursor": Path.home() / ".cursor" / "skills",
    "codex": Path.home() / ".codex" / "skills",
    "agents": Path.home() / ".agents" / "skills",
}

def _fetch_text(url: str) -> str:
    with urllib.request.urlopen(url, timeout=15) as resp:
        return resp.read().decode("utf-8")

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

def _install_pointer_data(data: dict, agent: str) -> None:
    src = data["source"]
    with tempfile.TemporaryDirectory() as tmp:
        target = _fetch_pinned_repo(src["repo"], src["commit_sha"], src.get("path", "."), Path(tmp))
        actual_hash = compute_tree_sha256(target)
        if src.get("tree_sha256") and actual_hash != src["tree_sha256"]:
            raise RuntimeError(f"{data['id']}: tree_sha256 mismatch")
        findings = scan_skill_directory(target)
        if any(f.severity == "ERROR" for f in findings):
            raise RuntimeError(f"{data['id']}: failed security scan")
        dest = AGENT_DIRS[agent] / data["name"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(target, dest, ignore=shutil.ignore_patterns(".git"))
    lock_path = Path("skillvouch.lock")
    lock_data = json.loads(lock_path.read_text()) if lock_path.exists() else {"skills": {}}
    lock_data["skills"][data["id"]] = {
        "repo": src["repo"],
        "commit_sha": src["commit_sha"],
        "tree_sha256": actual_hash,
        "installed_to": str(dest),
    }
    lock_path.write_text(json.dumps(lock_data, indent=2) + "\n")
    console.print(f"[green]Installed {data['id']} -> {dest}[/green]")

@app.command()
def audit(skill_dir: Path = typer.Argument(..., exists=True, file_okay=False)) -> None:
    """Audit a local skill folder."""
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
    sha = subprocess.check_output(["git", "ls-remote", repo_url, "HEAD"], text=True).split()[0]
    with tempfile.TemporaryDirectory() as tmp:
        target = _fetch_pinned_repo(repo_url, sha, path, Path(tmp))
        findings = scan_skill_directory(target)
        if any(f.severity == "ERROR" for f in findings):
            for f in findings:
                console.print(f"[red][{f.severity}][/red] {f.rule}: {f.message}")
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
def audit_registry(registry_dir: Path = typer.Option(Path("registry"), exists=True), pack_token_cap: int = 1500) -> None:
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
