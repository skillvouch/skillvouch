from __future__ import annotations
import re
from dataclasses import dataclass
from pathlib import Path
import tiktoken
import yaml

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "into", "is", "it", "of", "on", "or", "that", "the", "this", "to",
    "use", "used", "using", "when", "with", "skill", "agent", "user", "asks",
}

@dataclass
class SkillMeta:
    name: str
    description: str
    frontmatter_tokens: int
    raw_yaml: dict

def parse_skill_frontmatter(skill_dir: Path) -> SkillMeta:
    skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n", skill_md, re.S)
    if not match:
        raise ValueError(f"{skill_dir}/SKILL.md is missing YAML frontmatter")
    raw_block = match.group(1)
    data = yaml.safe_load(raw_block) or {}
    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    if not name or not description:
        raise ValueError(f"{skill_dir}/SKILL.md requires 'name' and 'description'")
    tokens = len(tiktoken.get_encoding("cl100k_base").encode(raw_block))
    return SkillMeta(name=name, description=description, frontmatter_tokens=tokens, raw_yaml=data)

def _keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9_-]{2,}", text.lower()) if w not in STOPWORDS}

def detect_trigger_collisions(skills: list[SkillMeta], threshold: float = 0.45) -> list[str]:
    collisions: list[str] = []
    for i in range(len(skills)):
        kw_a = _keywords(skills[i].description)
        for j in range(i + 1, len(skills)):
            kw_b = _keywords(skills[j].description)
            union = kw_a | kw_b
            if union and (len(kw_a & kw_b) / len(union)) >= threshold:
                collisions.append(f"Trigger overlap: '{skills[i].name}' <-> '{skills[j].name}'")
    return collisions
