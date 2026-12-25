from pathlib import Path
from skillvouch.frontmatter import SkillMeta, detect_trigger_collisions
from skillvouch.scanner import scan_skill_directory

FIXTURES = Path(__file__).parent / "fixtures"

def test_safe_skill_passes() -> None:
    assert scan_skill_directory(FIXTURES / "safe_skill") == []

def test_malicious_skill_is_blocked() -> None:
    rules = {f.rule for f in scan_skill_directory(FIXTURES / "malicious_skill")}
    assert {"bundled_dependencies", "pipe_to_shell", "untrusted_host", "dynamic_js_eval"} <= rules

def test_trigger_collision_detected() -> None:
    a = SkillMeta("a", "Creates architecture diagrams and system flowcharts.", 20, {})
    b = SkillMeta("b", "Creates system architecture diagrams and flowcharts.", 20, {})
    assert len(detect_trigger_collisions([a, b])) == 1
