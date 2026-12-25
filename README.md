# SkillVouch

[![CI Audit Gate](https://github.com/skillvouch/skillvouch/actions/workflows/pr-audit.yml/badge.svg)]([https://github.com/skillvouch/skillvouch/actions/workflows/pr-audit.yml](https://github.com/skillvouch/skillvouch/actions/workflows/pr-audit.yml))
[![Verified Skills](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/skillvouch/skillvouch/main/registry/badges/skills.json)](AUDIT_REPORT.md)
[![Domain Packs](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/skillvouch/skillvouch/main/registry/badges/packs.json)](AUDIT_REPORT.md)
[![Avg Tokens](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/skillvouch/skillvouch/main/registry/badges/avg-tokens.json)](AUDIT_REPORT.md)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-lightgrey.svg)](LICENSE)

**Commit-pinned registry, full-tree security auditor, and collision-tested Domain Packs for AI Agent Skills (`SKILL.md`).**

Think of SkillVouch as **Homebrew Core plus a security lockfile** for coding agents (Claude Code, Gemini CLI, Cursor, Codex, and `.agents/skills/`).

---

## Why SkillVouch Exists

Public `SKILL.md` repositories now number in the millions, but installing them safely is still broken in three ways:

1. **Supply-chain attacks bypass text scanners:** Markdown-only checks miss malicious setup scripts, bundled `node_modules`, and obfuscated `eval` payloads hidden inside a skill folder.
2. **Floating installs break trust:** Most installers pull straight from a mutable `main` branch. An author or attacker can silently change code after you install it.
3. **Prompt collisions and context bloat:** Installing 10 to 15 unrelated skills wastes permanent session tokens and causes vague trigger descriptions to hijack the wrong tasks.

SkillVouch fixes this by locking every skill to an immutable Git `commit_sha` + `tree_sha256`, scanning the full directory tree before install, and verifying curated **Domain Packs** together so sibling skills do not conflict.

---

## How It Works

```mermaid
flowchart LR
    PR([Contributor PR: pointer YAML]) --> CI[GitHub Actions Audit Gate]
    UP([Upstream GitHub Repo @ commit_sha]) --> CI
    CI --> C1[1. Commit-SHA & Tree Hash Check]
    CI --> C2[2. Full-Tree Security Scan]
    CI --> C3[3. Pack Collision & Token Cap Check]
    C1 & C2 & C3 --> GATE{All Checks Pass?}
    GATE -- No --> PR
    GATE -- Yes --> REG[(Pointer-Only Registry)]
    REG --> WEB([Web Explorer & Live Stats])
    REG --> CLI[Local vouch CLI via uvx]
    CLI --> LOCK[Verify tree_sha256 + skillvouch.lock]
    LOCK --> AGENTS([Claude / Gemini / Cursor / Codex])
```

---

## How to Use SkillVouch

Requires Python 3.11+ with [`uv`](https://docs.astral.sh/uv/) installed.

### 1. Audit any local skill folder (before you trust it)
Checks for bundled `node_modules`, binaries, `eval`/`runInThisContext`, `curl | sh` pipes, untrusted hosts, frontmatter validity, and exact token cost:
```bash
uvx skillvouch audit path/to/your-skill
```

### 2. Install a verified Domain Pack (one command)
Installs every pinned skill in the pack, verifies each `tree_sha256` locally, and records exact versions in `skillvouch.lock`:
```bash
uvx skillvouch install pack/visual-engineering --agent agents
```
Supported `--agent` targets: `claude`, `gemini`, `cursor`, `codex`, or `agents` (`~/.agents/skills`).

### 3. Install a single pinned skill
```bash
uvx skillvouch install visual/excalidraw-diagram --agent gemini
```

### 4. Browse the Web Catalog
Search verified skills and copy install commands at **[skillvouch.github.io/skillvouch](https://skillvouch.github.io/skillvouch/)**.

---

## Verified Domain Packs & Live Stats

<!-- SKILLVOUCH:TABLE:START -->
_Auto-updated: **2026-12-25 12:58 UTC** | **7** verified skills | **2** domain packs | **117** avg tokens/skill ([Full Audit Report](AUDIT_REPORT.md))_

### `pack/data-engineering` (Data Engineering and Lakehouse)
Install full pack: `uvx skillvouch install pack/data-engineering --agent agents` | Pack token budget: **668 / 1500**

| Skill ID | Upstream Repo | Pinned SHA | Tokens | License | Install |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `data/ab-testing` | [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) | `52e78c716a` | 92 | MIT | `uvx skillvouch install data/ab-testing` |
| `data/ad-creative` | [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) | `52e78c716a` | 112 | MIT | `uvx skillvouch install data/ad-creative` |
| `data/open-code-review-delegate` | [alibaba/open-code-review](https://github.com/alibaba/open-code-review) | `34f6eda725` | 202 | Apache-2.0 | `uvx skillvouch install data/open-code-review-delegate` |
| `data/open-code-review` | [alibaba/open-code-review](https://github.com/alibaba/open-code-review) | `34f6eda725` | 211 | Apache-2.0 | `uvx skillvouch install data/open-code-review` |
| `data/skill-inspector` | [NVIDIA/SkillSpector](https://github.com/NVIDIA/SkillSpector) | `c41a67a6e4` | 51 | Apache-2.0 | `uvx skillvouch install data/skill-inspector` |

### `pack/visual-engineering` (Visual Storytelling and Technical Diagramming)
Install full pack: `uvx skillvouch install pack/visual-engineering --agent agents` | Pack token budget: **149 / 1500**

| Skill ID | Upstream Repo | Pinned SHA | Tokens | License | Install |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `visual/excalidraw-diagram` | [coleam00/excalidraw-diagram-skill](https://github.com/coleam00/excalidraw-diagram-skill) | `8646fcc9f7` | 38 | MIT | `uvx skillvouch install visual/excalidraw-diagram` |
| `visual/visual-explainer` | [nicobailon/visual-explainer](https://github.com/nicobailon/visual-explainer) | `916b21212e` | 111 | MIT | `uvx skillvouch install visual/visual-explainer` |
<!-- SKILLVOUCH:TABLE:END -->

---

## How to Onboard Your Skill (Contributors)

SkillVouch is a **pointer-only registry**. Original authors keep 100% ownership, attribution, and GitHub stars. Choose whichever path is easiest for you:

### Path 1: Pull Request (Recommended for Developers)
1. Fork and clone this repository, then run `vouch pin` on a public GitHub skill repo with an open-source license:
   ```bash
   uv sync
   uv run vouch pin https://github.com/<owner>/<repo> \
     --id <category>/<skill-name> \
     --pack <pack-name> \
     --path "." \
     --out registry/skills/<category>/<skill-name>.yaml
   ```
2. Add the new skill ID to its pack file under `registry/packs/<pack-name>.yaml`.
3. Refresh the auto-generated stats and verify locally:
   ```bash
   uv run python scripts/update_docs.py
   uv run vouch audit-registry
   ```
4. Open a Pull Request. The `audit` GitHub Action verifies your pin, hash, security scan, and pack collision rules automatically.

### Path 2: GitHub Issue (Zero Local Setup)
Don't want to clone the repo or run the CLI? [Open a Skill Submission Issue](https://github.com/skillvouch/skillvouch/issues/new?template=submit-skill.yml) with the upstream GitHub repo URL, subpath, and license. A maintainer will audit, pin, and onboard it for you.

---

## Ownership, Trademarks & Removal Policy

- **Metadata only:** SkillVouch stores factual metadata pointers (`repo`, `commit_sha`, `tree_sha256`, `license`, and token counts). It does not copy, mirror, or redistribute third-party skill code.
- **No affiliation:** All indexed skills, repository names, and trademarks belong to their respective authors and organizations. Listing a repository does not imply endorsement.
- **Author opt-out:** If you own an upstream repository listed here and want your pointer removed, open a [GitHub Issue](https://github.com/skillvouch/skillvouch/issues) with the skill ID and we will remove it promptly.

## License

Apache-2.0 (applies to the SkillVouch CLI, workflows, and registry tooling). Indexed upstream skills retain their original licenses.
