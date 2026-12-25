from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "registry" / "skills"
PACKS_DIR = ROOT / "registry" / "packs"

API_BASE = "https" + "://" + "api.github.com"
ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC"}
MIN_STARS = int(os.environ.get("DISCOVER_MIN_STARS", "30"))
MAX_NEW = int(os.environ.get("DISCOVER_MAX_NEW", "5"))
MAX_PER_REPO = int(os.environ.get("DISCOVER_MAX_PER_REPO", "2"))

DENYLIST_TERMS = {
    "game", "opengame", "gamedev", "minecraft", "roblox", "unity", "unreal",
    "awesome-", "dotfiles", "starter-template", "boilerplate", "cheatsheet",
}

DOMAINS: dict[str, dict] = {
    "visual-engineering": {
        "title": "Visual Storytelling and Technical Diagramming",
        "category": "visual",
        "keywords": {
            "visual", "diagram", "excalidraw", "mermaid", "chart", "infographic",
            "slide", "pptx", "canvas", "design", "frontend", "svg", "d3", "remotion", "ui",
        },
        "queries": [
            "topic:agent-skills diagram OR visual OR infographic OR pptx OR design",
            "SKILL.md excalidraw OR mermaid OR infographic OR frontend OR slides",
            "topic:claude-skills design OR visual OR diagram OR pptx",
        ],
    },
    "data-engineering": {
        "title": "Data Engineering and Lakehouse",
        "category": "data",
        "keywords": {
            "data", "sql", "spark", "pyspark", "dbt", "lakehouse", "iceberg",
            "delta", "airflow", "kafka", "warehouse", "etl", "bigquery",
            "snowflake", "databricks", "duckdb", "postgres", "analytics", "pipeline",
        },
        "queries": [
            "topic:agent-skills sql OR dbt OR spark OR data OR postgres",
            "SKILL.md dbt OR duckdb OR snowflake OR databricks OR iceberg",
            "topic:claude-skills sql OR data OR postgres OR analytics",
        ],
    },
    "applied-ai": {
        "title": "Applied AI, RAG, and Evaluation",
        "category": "ai",
        "keywords": {
            "rag", "llm", "eval", "evaluation", "prompt", "embedding", "fine-tune",
            "pytorch", "vector", "inference", "mlops", "retrieval", "benchmark", "model",
        },
        "queries": [
            "topic:agent-skills rag OR llm OR eval OR prompt OR vector",
            "SKILL.md rag OR evaluation OR embedding OR benchmark OR mlops",
            "topic:claude-skills rag OR llm OR prompt OR eval",
        ],
    },
    "agent-ops": {
        "title": "AI Agent Orchestration and Tooling",
        "category": "agent",
        "keywords": {
            "agent", "mcp", "orchestrat", "workflow", "tool", "claude", "gemini",
            "cursor", "codex", "automation", "memory", "subagent", "multi-agent",
        },
        "queries": [
            "topic:agent-skills mcp OR workflow OR subagent OR memory OR automation",
            "topic:claude-skills mcp OR agent OR workflow OR automation",
            "SKILL.md mcp OR subagent OR orchestration OR cursor",
        ],
    },
}


def gh_get(url: str) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "skillvouch-discovery-bot",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")


def existing_skill_keys() -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for p in SKILLS_DIR.rglob("*.yaml"):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        src = data["source"]
        keys.add((src["repo"].rstrip("/").lower(), src.get("path", ".").strip("/")))
    return keys


def repo_text(repo: dict, subpath: str = "") -> str:
    return " ".join([
        repo.get("name") or "",
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
        subpath,
    ]).lower()


def is_denylisted(repo: dict) -> bool:
    blob = repo_text(repo)
    return any(term in blob for term in DENYLIST_TERMS)


def matches_domain(repo: dict, subpath: str, keywords: set[str]) -> bool:
    blob = repo_text(repo, subpath)
    return any(kw in blob for kw in keywords)


def find_skill_subpaths(full_name: str, branch: str) -> list[str]:
    try:
        tree = gh_get(ff"{API_BASE}/repos/{full_name}/git/trees/{branch}?recursive=1")
    except Exception:
        return []
    paths: list[str] = []
    for entry in tree.get("tree", []):
        path = entry.get("path", "")
        if path == "SKILL.md":
            paths.append(".")
        elif path.endswith("/SKILL.md"):
            paths.append(str(Path(path).parent))
    return paths[:MAX_PER_REPO]


def search_domain_repos(domain_cfg: dict) -> list[dict]:
    by_full_name: dict[str, dict] = {}
    for base_q in domain_cfg["queries"]:
        q = f"{base_q} stars:>={MIN_STARS} archived:false"
        params = urllib.parse.urlencode({
            "q": q,
            "sort": "stars",
            "order": "desc",
            "per_page": "30",
        })
        url = ff"{API_BASE}/search/repositories?{params}"
        try:
            for item in gh_get(url).get("items", []):
                by_full_name[item["full_name"].lower()] = item
        except Exception as exc:
            print(f"WARN: Search query failed ({q}): {exc}")
    return sorted(by_full_name.values(), key=lambda r: r.get("stargazers_count", 0), reverse=True)


def pack_token_total(pack_data: dict) -> int:
    total = 0
    for sid in pack_data.get("skills", []):
        p = SKILLS_DIR / f"{sid}.yaml"
        if p.exists():
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
            total += int(d.get("audit", {}).get("frontmatter_tokens", 0))
    return total


def main() -> None:
    domain = os.environ.get("DISCOVER_DOMAIN", "").strip()
    if domain not in DOMAINS:
        raise SystemExit(f"DISCOVER_DOMAIN must be one of: {', '.join(DOMAINS)}")

    cfg = DOMAINS[domain]
    category = cfg["category"]
    known = existing_skill_keys()
    candidates = search_domain_repos(cfg)
    print(f"[{domain}] Scanning {len(candidates)} candidate repos (min_stars={MIN_STARS}, max_new={MAX_NEW})...")

    pack_file = PACKS_DIR / f"{domain}.yaml"
    added: list[str] = []

    for repo in candidates:
        if len(added) >= MAX_NEW:
            break
        html_url = repo["html_url"].rstrip("/")
        if html_url.lower().endswith("/skillvouch") or is_denylisted(repo):
            continue
        spdx = (repo.get("license") or {}).get("spdx_id")
        if spdx not in ALLOWED_LICENSES:
            continue

        for subpath in find_skill_subpaths(repo["full_name"], repo.get("default_branch", "main")):
            if len(added) >= MAX_NEW:
                break
            key = (html_url.lower(), subpath.strip("/"))
            if key in known or not matches_domain(repo, subpath, cfg["keywords"]):
                continue

            raw_slug = Path(subpath).name if subpath not in (".", "./") else repo["name"]
            slug = slugify(raw_slug)
            skill_id = f"{category}/{slug}"
            out_file = SKILLS_DIR / category / f"{slug}.yaml"
            if out_file.exists():
                continue

            res = subprocess.run(
                [
                    "uv", "run", "vouch", "pin", html_url,
                    "--id", skill_id,
                    "--pack", domain,
                    "--path", subpath,
                    "--license", spdx,
                    "--out", str(out_file),
                ]
            )
            if res.returncode != 0:
                if out_file.exists():
                    out_file.unlink()
                continue

            existed_before = pack_file.exists()
            old_pack_text = pack_file.read_text(encoding="utf-8") if existed_before else None
            pack_data = (
                yaml.safe_load(old_pack_text)
                if existed_before
                else {
                    "schema_version": 1,
                    "id": domain,
                    "title": cfg["title"],
                    "token_cap": 1500,
                    "skills": [],
                }
            )

            new_tokens = int(
                yaml.safe_load(out_file.read_text(encoding="utf-8"))
                .get("audit", {})
                .get("frontmatter_tokens", 0)
            )
            if pack_token_total(pack_data) + new_tokens > pack_data.get("token_cap", 1500):
                print(f"SKIP: {skill_id} exceeds token_cap for pack/{domain}")
                out_file.unlink()
                continue

            pack_data.setdefault("skills", []).append(skill_id)
            pack_file.write_text(yaml.safe_dump(pack_data, sort_keys=False), encoding="utf-8")

            audit = subprocess.run(["uv", "run", "vouch", "audit-registry"])
            if audit.returncode != 0:
                print(f"ROLLBACK: {skill_id} failed audit-registry (collision or cap).")
                out_file.unlink()
                if existed_before and old_pack_text is not None:
                    pack_file.write_text(old_pack_text, encoding="utf-8")
                elif pack_file.exists():
                    pack_file.unlink()
                continue

            added.append(f"{skill_id} ({repo.get('stargazers_count', 0)}★)")
            known.add(key)

    if added:
        subprocess.run(["uv", "run", "python", "scripts/update_docs.py"], check=True)
        print(f"[{domain}] Discovered and verified:\n  - " + "\n  - ".join(added))
    else:
        print(f"[{domain}] No new passing skills discovered in this run.")


if __name__ == "__main__":
    main()
