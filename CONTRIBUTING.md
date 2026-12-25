# Contributing to SkillVouch

Thanks for helping keep the AI Agent Skill ecosystem verifiable and safe!

## Onboarding a Skill

### Path 1: Pull Request (Developers)
1. Fork and clone the repository, then run `uv sync`.
2. Pin a public, open-source skill repository (MIT, Apache-2.0, BSD, or ISC):
   ```bash
   uv run vouch pin <github-repo-url> \
     --id <category>/<skill-name> \
     --pack <pack-name> \
     --path "." \
     --license <SPDX-ID> \
     --out registry/skills/<category>/<skill-name>.yaml
   ```
3. Add `<category>/<skill-name>` to `registry/packs/<pack-name>.yaml`.
4. Refresh docs and verify locally:
   ```bash
   uv run python scripts/update_docs.py
   uv run vouch audit-registry
   uv run pytest -v
   ```
5. Open a Pull Request.

### Path 2: GitHub Issue (Zero Local Setup)
Open a **Submit a Skill** issue with the upstream repo URL, subpath, and license. Our automation bot will audit, pin, and open a PR for maintainer review.

## Code Contributions
- Keep PRs focused and include `pytest` coverage for new scanner rules or CLI commands.
- Ensure `uv run pytest -v` and `uv run vouch audit-registry` pass before requesting review.
