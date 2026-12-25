from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import re
import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "registry" / "skills"
PACKS_DIR = ROOT / "registry" / "packs"
BADGES_DIR = ROOT / "registry" / "badges"
README_PATH = ROOT / "README.md"
REPORT_PATH = ROOT / "AUDIT_REPORT.md"

START_MARKER = "<!-- SKILLVOUCH:TABLE:START -->"
END_MARKER = "<!-- SKILLVOUCH:TABLE:END -->"


def load_yaml_files(folder: Path, pattern: str) -> list[dict]:
    return [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(folder.glob(pattern))]


def write_badge(filename: str, label: str, message: str, color: str) -> None:
    BADGES_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "schemaVersion": 1,
        "label": label,
        "message": message,
        "color": color,
    }
    (BADGES_DIR / filename).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    skills = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(SKILLS_DIR.rglob("*.yaml"))]
    packs = load_yaml_files(PACKS_DIR, "*.yaml")
    skills_by_id = {s["id"]: s for s in skills}
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    total_skills = len(skills)
    total_packs = len(packs)
    total_tokens = sum(int(s.get("audit", {}).get("frontmatter_tokens", 0)) for s in skills)
    avg_tokens = round(total_tokens / total_skills) if total_skills else 0

    write_badge("skills.json", "verified skills", str(total_skills), "brightgreen")
    write_badge("packs.json", "domain packs", str(total_packs), "blue")
    write_badge("avg-tokens.json", "avg frontmatter tokens", str(avg_tokens), "informational")

    table_lines = [
        f"_Auto-updated: **{now_utc}** | **{total_skills}** verified skills | **{total_packs}** domain packs | **{avg_tokens}** avg tokens/skill ([Full Audit Report](AUDIT_REPORT.md))_",
        "",
    ]
    for pack in packs:
        pack_skills = [skills_by_id[sid] for sid in pack.get("skills", []) if sid in skills_by_id]
        pack_tokens = sum(int(s.get("audit", {}).get("frontmatter_tokens", 0)) for s in pack_skills)
        cap = pack.get("token_cap", 1500)
        table_lines.append(f"### `pack/{pack['id']}` ({pack['title']})")
        table_lines.append(f"Install full pack: `uvx skillvouch install pack/{pack['id']} --agent agents` | Pack token budget: **{pack_tokens} / {cap}**")
        table_lines.append("")
        table_lines.append("| Skill ID | Upstream Repo | Pinned SHA | Tokens | License | Install |")
        table_lines.append("| :--- | :--- | :--- | ---: | :--- | :--- |")
        for s in pack_skills:
            repo = s["source"]["repo"]
            short_repo = repo.replace("[https://github.com/](https://github.com/)", "")
            sha = s["source"]["commit_sha"][:10]
            tok = s.get("audit", {}).get("frontmatter_tokens", "-")
            lic = s.get("license", "N/A")
            table_lines.append(
                f"| `{s['id']}` | [{short_repo}]({repo}) | `{sha}` | {tok} | {lic} | `uvx skillvouch install {s['id']}` |"
            )
        table_lines.append("")

    generated_block = f"{START_MARKER}\n" + "\n".join(table_lines).rstrip() + f"\n{END_MARKER}"

    readme = README_PATH.read_text(encoding="utf-8")
    pattern = re.compile(f"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}", re.S)
    if not pattern.search(readme):
        raise SystemExit("README.md is missing SKILLVOUCH:TABLE markers.")
    README_PATH.write_text(pattern.sub(generated_block, readme), encoding="utf-8")

    report_lines = [
        "# SkillVouch Registry Audit Report",
        "",
        f"Last generated: **{now_utc}**",
        "",
        "## Summary",
        f"- **Verified Skills:** {total_skills}",
        f"- **Domain Packs:** {total_packs}",
        f"- **Total Frontmatter Tokens (all skills):** {total_tokens}",
        f"- **Average Tokens per Skill:** {avg_tokens}",
        "",
        "## Pinned Skill Inventory",
        "",
        "| Skill ID | Name | Pinned Commit SHA | Tree SHA-256 (Prefix) | Tokens | License | Status |",
        "| :--- | :--- | :--- | :--- | ---: | :--- | :--- |",
    ]
    for s in skills:
        sha = s["source"]["commit_sha"][:12]
        tree = (s["source"].get("tree_sha256") or "unhashed")[:12]
        tok = s.get("audit", {}).get("frontmatter_tokens", "-")
        lic = s.get("license", "N/A")
        status = s.get("audit", {}).get("status", "verified")
        report_lines.append(f"| `{s['id']}` | `{s['name']}` | `{sha}` | `{tree}` | {tok} | {lic} | {status} |")

    REPORT_PATH.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"Updated badges, README.md, and AUDIT_REPORT.md ({total_skills} skills, {total_packs} packs).")


if __name__ == "__main__":
    main()
