from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent


def extract_field(body: str, heading: str) -> str:
    match = re.search(rf"###\s*{re.escape(heading)}\s*\n+([^\n#]+)", body)
    return match.group(1).strip() if match else ""


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")


def main() -> None:
    body = os.environ.get("ISSUE_BODY", "")
    repo_url = extract_field(body, "Upstream GitHub Repository URL").rstrip("/")
    subpath = extract_field(body, "Subpath to SKILL.md folder") or "."
    pack = extract_field(body, "Suggested Domain Pack")
    license_id = extract_field(body, "Upstream License") or "MIT"

    if not repo_url.startswith("[https://github.com/](https://github.com/)"):
        raise SystemExit(f"Invalid GitHub URL in issue: {repo_url!r}")

    if not pack or pack.startswith("other"):
        pack = "community-discovered"
    pack = slugify(pack)

    category = pack.split("-")[0] if "-" in pack else pack
    raw_slug = Path(subpath).name if subpath not in (".", "./") else repo_url.rstrip("/").split("/")[-1]
    skill_slug = slugify(raw_slug)
    skill_id = f"{category}/{skill_slug}"
    out_file = ROOT / "registry" / "skills" / category / f"{skill_slug}.yaml"

    subprocess.run(
        [
            "uv", "run", "vouch", "pin", repo_url,
            "--id", skill_id,
            "--pack", pack,
            "--path", subpath,
            "--license", license_id,
            "--out", str(out_file),
        ],
        check=True,
    )

    pack_file = ROOT / "registry" / "packs" / f"{pack}.yaml"
    if pack_file.exists():
        pack_data = yaml.safe_load(pack_file.read_text(encoding="utf-8"))
    else:
        pack_data = {
            "schema_version": 1,
            "id": pack,
            "title": pack.replace("-", " ").title(),
            "token_cap": 1500,
            "skills": [],
        }

    if skill_id not in pack_data.get("skills", []):
        pack_data.setdefault("skills", []).append(skill_id)
        pack_file.write_text(yaml.safe_dump(pack_data, sort_keys=False), encoding="utf-8")

    subprocess.run(["uv", "run", "python", "scripts/update_docs.py"], check=True)
    subprocess.run(["uv", "run", "vouch", "audit-registry"], check=True)
    print(f"Onboarded {skill_id} into pack/{pack}.")


if __name__ == "__main__":
    main()
