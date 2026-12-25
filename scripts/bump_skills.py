from __future__ import annotations

import subprocess
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "registry" / "skills"


def main() -> None:
    bumped = 0
    for pointer_file in sorted(SKILLS_DIR.rglob("*.yaml")):
        original_text = pointer_file.read_text(encoding="utf-8")
        data = yaml.safe_load(original_text)
        src = data["source"]
        repo = src["repo"]
        current_sha = src["commit_sha"]

        try:
            latest_sha = subprocess.check_output(
                ["git", "ls-remote", repo, "HEAD"], text=True, timeout=20
            ).split()[0]
        except Exception as exc:
            print(f"WARN: Could not check {repo}: {exc}")
            continue

        if latest_sha == current_sha:
            continue

        pack = (data.get("packs") or ["community-discovered"])[0]
        result = subprocess.run(
            [
                "uv", "run", "vouch", "pin", repo,
                "--id", data["id"],
                "--pack", pack,
                "--path", src.get("path", "."),
                "--license", data.get("license", "MIT"),
                "--out", str(pointer_file),
            ]
        )
        if result.returncode != 0:
            print(f"WARN: New commit {latest_sha[:10]} for {data['id']} failed audit; keeping old pin.")
            pointer_file.write_text(original_text, encoding="utf-8")
        else:
            print(f"Bumped {data['id']}: {current_sha[:10]} -> {latest_sha[:10]}")
            bumped += 1

    if bumped > 0:
        subprocess.run(["uv", "run", "python", "scripts/update_docs.py"], check=True)
        subprocess.run(["uv", "run", "vouch", "audit-registry"], check=True)
    print(f"Done. Bumped {bumped} skill(s).")


if __name__ == "__main__":
    main()
