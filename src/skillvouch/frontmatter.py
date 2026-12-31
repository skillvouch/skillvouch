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
    "help", "helps", "can", "will", "should", "need", "needs", "want", "wants",
}


@dataclass
class SkillMeta:
    name: str
    description: str
    frontmatter_tokens: int
    raw_yaml: dict
    body_tokens: int = 0


@dataclass
class TriggerCollision:
    skill_a: str
    skill_b: str
    similarity: float
    shared_terms: list[str]

    def format_message(self) -> str:
        terms = ", ".join(self.shared_terms[:6])
        return (
            f"Trigger overlap ({self.similarity:.0%}): "
            f"'{self.skill_a}' <-> '{self.skill_b}' (shared: {terms})"
        )


def parse_skill_frontmatter(skill_dir: Path) -> SkillMeta:
    skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", skill_md, re.S)
    if not match:
        raise ValueError(f"{skill_dir}/SKILL.md is missing YAML frontmatter")
    raw_block = match.group(1)
    body = match.group(2)
    data = yaml.safe_load(raw_block) or {}
    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    if not name or not description:
        raise ValueError(f"{skill_dir}/SKILL.md requires 'name' and 'description'")
    enc = tiktoken.get_encoding("cl100k_base")
    tokens = len(enc.encode(raw_block))
    body_tokens = len(enc.encode(body)) if body.strip() else 0
    return SkillMeta(
        name=name,
        description=description,
        frontmatter_tokens=tokens,
        raw_yaml=data,
        body_tokens=body_tokens,
    )


def _normalize_word(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _keywords(text: str) -> set[str]:
    raw_words = re.findall(r"[a-z0-9][a-z0-9_-]{2,}", text.lower())
    return {_normalize_word(w) for w in raw_words if w not in STOPWORDS}


def analyze_trigger_collisions(
    skills: list[SkillMeta],
    threshold: float = 0.45,
) -> list[TriggerCollision]:
    collisions: list[TriggerCollision] = []
    for i in range(len(skills)):
        kw_a = _keywords(skills[i].description)
        for j in range(i + 1, len(skills)):
            kw_b = _keywords(skills[j].description)
            union = kw_a | kw_b
            shared = sorted(kw_a & kw_b)
            if union:
                sim = len(shared) / len(union)
                if sim >= threshold:
                    collisions.append(
                        TriggerCollision(
                            skill_a=skills[i].name,
                            skill_b=skills[j].name,
                            similarity=sim,
                            shared_terms=shared,
                        )
                    )
    collisions.sort(key=lambda c: -c.similarity)
    return collisions


def detect_trigger_collisions(skills: list[SkillMeta], threshold: float = 0.45) -> list[str]:
    return [c.format_message() for c in analyze_trigger_collisions(skills, threshold=threshold)]
