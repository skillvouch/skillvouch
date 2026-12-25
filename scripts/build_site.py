from pathlib import Path
import html, yaml

skills = [yaml.safe_load(p.read_text()) for p in sorted(Path("registry/skills").rglob("*.yaml"))]
packs = [yaml.safe_load(p.read_text()) for p in sorted(Path("registry/packs").glob("*.yaml"))]

cards = []
for s in skills:
    cmd = f"uvx skillvouch install {s['id']}"
    cards.append(f"""
    <div class="card" data-search="{html.escape((s['id'] + ' ' + s['name'] + ' ' + ' '.join(s.get('packs', []))).lower())}">
      <h3>{html.escape(s['name'])}</h3>
      <p><b>ID:</b> {html.escape(s['id'])} &middot; <b>License:</b> {html.escape(s.get('license', 'N/A'))} &middot; <b>Tokens:</b> {s.get('audit', {}).get('frontmatter_tokens', '?')}</p>
      <p><b>Pinned SHA:</b> <code>{html.escape(s['source']['commit_sha'][:12])}</code> &middot; <a href="{html.escape(s['source']['repo'])}" target="_blank">Source Repo</a></p>
      <pre><code>{html.escape(cmd)}</code></pre>
    </div>""")

pack_items = "".join(
    f"<li><b>{html.escape(p['title'])}</b>: <code>uvx skillvouch install pack/{html.escape(p['id'])}</code> ({len(p.get('skills', []))} skills)</li>"
    for p in packs
)

page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SkillVouch Registry</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; color: #0f172a; background: #f8fafc; }}
  input {{ width: 100%; padding: 0.7rem; font-size: 1rem; margin: 1rem 0; border: 1px solid #cbd5e1; border-radius: 6px; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 1rem; margin-bottom: 1rem; }}
  pre {{ background: #0f172a; color: #e2e8f0; padding: 0.7rem; border-radius: 6px; overflow-x: auto; }}
</style></head><body>
  <h1>SkillVouch Registry</h1>
  <p>Commit-pinned, full-tree audited AI Agent Skills (<code>SKILL.md</code>).</p>
  <h2>Domain Packs</h2><ul>{pack_items}</ul>
  <h2>Verified Skills ({len(skills)})</h2>
  <input id="q" placeholder="Filter skills by name, pack, or ID..." oninput="filterCards()">
  <div id="list">{"".join(cards)}</div>
  <script>
    function filterCards() {{
      const q = document.getElementById('q').value.toLowerCase();
      document.querySelectorAll('.card').forEach(c => c.style.display = c.dataset.search.includes(q) ? '' : 'none');
    }}
  </script>
</body></html>"""

Path("site").mkdir(exist_ok=True)
Path("site/index.html").write_text(page, encoding="utf-8")
print(f"Built site/index.html with {len(skills)} skills.")
