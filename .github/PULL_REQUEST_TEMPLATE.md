## Summary
<!-- Briefly describe the skill(s) added or code change made. -->

## Type of Change
- [ ] Skill onboarding / version bump
- [ ] CLI or security scanner improvement
- [ ] Documentation / CI / automation

## Verification Checklist
- [ ] Upstream repository has a verified OSI open-source license (if onboarding a skill)
- [ ] `uv run pytest -v` passes locally
- [ ] `uv run vouch audit-registry` passes with zero security or collision errors
- [ ] `uv run python scripts/update_docs.py` run (if registry files changed)
