from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "registry" / "skills"
PACKS_DIR = ROOT / "registry" / "packs"
ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "ISC"}
MIN_STARS = int(os.environ.get("DISCOVER_MIN_STARS", "25"))
MAX_NEW = int(os.environ.get("DISCOVER_MAX_NEW", "3"))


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


def existing_repos() -> set[str]:
    repos: set[str] = set()
    for p in SKILLS_DIR.rglob("*.yaml"):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        repos.add(data["source"]["repo"].rstrip("/").lower())
    return repos


def find_skill_subpath(full_name: str, branch: str) -> str | None:
    try:
        tree = gh_get(f"[https://api.github.com/repos/](https://api.github.com/repos/){full_name}/git/trees/{branch}?recursive=1")
    except Exception:
        return None
    for entry in tree.get("tree", []):
        path = entry.get("path", "")
        if path == "SKILL.md":
            return "."
        if path.endswith("/SKILL.md"):
            return str(Path(path).parent)
    return None


def main() -> None:
    known = existing_repos()
    query = f"topic:agent-skills+stars:>={MIN_STARS}+archived:false"
    search_url = f"[https://api.github.com/search/repositories?q=](https://api.github.com/search/repositories?q=){query}&sort=updated&order=desc&per_page=25"
    results = gh_get(search_url).get("items", [])

    pack_file = PACKS_DIR / "community-discovered.yaml"
    if pack_file.exists():
        pack_data = yaml.safe_load(pack_file.read_text(encoding="utf-8"))
    else:
        pack_data = {
            "schema_version": 1,
            "id": "community-discovered",
            "title": "Community Discovered Skills (Auto-Audited)",
            "token_cap": 1500,
            "skills": [],
        }

    added: list[str] = []
    for repo in results:
        if len(added) >= MAX_NEW:
            break
        html_url = repo["html_url"].rstrip("/")
        if html_url.lower() in known or html_url.lower().endswith("/skillvouch"):
            continue
        spdx = (repo.get("license") or {}).get("spdx_id")
        if spdx not in ALLOWED_LICENSES:
            continue

        subpath = find_skill_subpath(repo["full_name"], repo.get("default_branch", "main"))
        if subpath is None:
            continue

        slug = slugify(repo["name"])
        skill_id = f"community/{slug}"
        out_file = SKILLS_DIR / "community" / f"{slug}.yaml"
        if out_file.exists():
            continue

        res = subprocess.run(
            [
                "uv", "run", "vouch", "pin", html_url,
                "--id", skill_id,
                "--pack", "community-discovered",
                "--path", subpath,
                "--license", spdx,
                "--out", str(out_file),
            ]
        )
        if res.returncode == 0:
            pack_data.setdefault("skills", []).append(skill_id)
            added.append(skill_id)
            known.add(html_url.lower())
        elif out_file.exists():
            out_file.unlink()

    if added:
        pack_file.write_text(yaml.safe_dump(pack_data, sort_keys=False), encoding="utf-8")
        subprocess.run(["uv", "run", "python", "scripts/update_docs.py"], check=True)
        subprocess.run(["uv", "run", "vouch", "audit-registry"], check=True)
        print(f"Discovered and pinned {len(added)} skill(s): {', '.join(added)}")
    else:
        print("No new passing skills discovered in this run.")


if __name__ == "__main__":
    main()
