from pathlib import Path
import html
import yaml

skills = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(Path("registry/skills").rglob("*.yaml"))]
packs = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(Path("registry/packs").glob("*.yaml"))]
skills_by_id = {s["id"]: s for s in skills}

total_skills = len(skills)
total_packs = len(packs)
total_tokens = sum(int(s.get("audit", {}).get("frontmatter_tokens", 0)) for s in skills)
avg_tokens = round(total_tokens / total_skills) if total_skills else 0

pack_cards = []
for p in packs:
    pack_skills = [skills_by_id[sid] for sid in p.get("skills", []) if sid in skills_by_id]
    used_tokens = sum(int(s.get("audit", {}).get("frontmatter_tokens", 0)) for s in pack_skills)
    cap = int(p.get("token_cap", 1500))
    pct = min(100, round((used_tokens / cap) * 100)) if cap else 0
    pack_id = html.escape(p["id"])
    pack_title = html.escape(p.get("title", p["id"]))
    pack_desc = html.escape(p.get("description", "Collision-tested, commit-pinned Domain Pack."))
    pack_cards.append(f"""
    <div class="pack-card">
      <div class="pack-head">
        <div>
          <span class="pill">pack/{pack_id}</span>
          <h3>{pack_title}</h3>
        </div>
        <span class="meta-badge">{len(pack_skills)} skills</span>
      </div>
      <p class="muted">{pack_desc}</p>
      <div class="budget-row">
        <span>Context token budget</span>
        <span><strong>{used_tokens}</strong> / {cap} tokens ({pct}%)</span>
      </div>
      <div class="bar"><div class="bar-fill" style="width: {pct}%"></div></div>
      <div class="cmd-box">
        <code class="cmd-text" data-base="uvx skillvouch install pack/{pack_id}">uvx skillvouch install pack/{pack_id} --agent agents</code>
        <button class="copy-btn" onclick="copyCmd(this)">Copy</button>
      </div>
    </div>""")

skill_cards = []
for s in skills:
    sid = html.escape(s["id"])
    name = html.escape(s["name"])
    lic = html.escape(str(s.get("license", "N/A")))
    tok = int(s.get("audit", {}).get("frontmatter_tokens", 0))
    sha = html.escape(s["source"]["commit_sha"][:12])
    repo = html.escape(s["source"]["repo"])
    pack_tags = "".join(f'<span class="tag">{html.escape(pk)}</span>' for pk in s.get("packs", []))
    search_blob = html.escape(
        f"{s['id']} {s['name']} {lic} {' '.join(s.get('packs', []))} {s['source']['repo']}".lower()
    )
    skill_cards.append(f"""
    <div class="card" data-search="{search_blob}">
      <div class="card-head">
        <div>
          <h3>{name}</h3>
          <div class="card-id">{sid}</div>
        </div>
        <span class="grade-badge">Verified · {tok} tok</span>
      </div>
      <div class="tags">{pack_tags}<span class="tag tag-neutral">{lic}</span><span class="tag tag-mono">@{sha}</span></div>
      <div class="cmd-box">
        <code class="cmd-text" data-base="uvx skillvouch install {sid}">uvx skillvouch install {sid} --agent agents</code>
        <button class="copy-btn" onclick="copyCmd(this)">Copy</button>
      </div>
      <div class="card-foot">
        <a href="{repo}" target="_blank" rel="noopener">View upstream repo &rarr;</a>
      </div>
    </div>""")

page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>SkillVouch — Security Auditor & Commit-Pinned Registry for AI Agent Skills</title>
  <style>
    :root {{
      --bg: #0b1020;
      --surface: #121a2f;
      --surface-2: #18233f;
      --border: #263459;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #34d399;
      --code-bg: #070b16;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      margin: 0;
      color: var(--text);
      background: radial-gradient(circle at top, #172554 0%, var(--bg) 50%);
      min-height: 100vh;
    }}
    .wrap {{ max-width: 980px; margin: 0 auto; padding: 2.5rem 1.25rem 4rem; }}
    header {{ text-align: center; margin-bottom: 2.5rem; }}
    h1 {{ font-size: 2.4rem; margin: 0 0 0.6rem; letter-spacing: -0.02em; }}
    .subtitle {{ color: var(--muted); font-size: 1.08rem; max-width: 680px; margin: 0 auto 1.5rem; line-height: 1.5; }}
    .hero-box {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 1.25rem;
      max-width: 640px;
      margin: 0 auto 1.5rem;
      text-align: left;
    }}
    .hero-label {{ font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--accent); margin-bottom: 0.5rem; font-weight: 600; }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 0.85rem;
      margin-bottom: 2rem;
    }}
    .stat {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 0.9rem 1rem;
      text-align: center;
    }}
    .stat-val {{ font-size: 1.6rem; font-weight: 700; color: var(--green); }}
    .stat-lbl {{ font-size: 0.82rem; color: var(--muted); margin-top: 0.2rem; }}
    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 1.25rem;
    }}
    .agent-picker {{ display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; }}
    .agent-btn {{
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 0.35rem 0.8rem;
      font-size: 0.85rem;
      cursor: pointer;
    }}
    .agent-btn.active {{ background: var(--accent); color: #082f49; border-color: var(--accent); font-weight: 600; }}
    input#q {{
      width: 100%;
      padding: 0.75rem 1rem;
      font-size: 0.98rem;
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      margin-bottom: 1.25rem;
    }}
    h2 {{ font-size: 1.35rem; margin: 2rem 0 1rem; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 1rem; }}
    .card, .pack-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 1.15rem;
    }}
    .card-head, .pack-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 0.75rem; }}
    .card h3, .pack-card h3 {{ margin: 0.2rem 0; font-size: 1.1rem; }}
    .card-id {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.82rem; color: var(--muted); }}
    .muted {{ color: var(--muted); font-size: 0.92rem; line-height: 1.45; }}
    .pill {{ display: inline-block; font-size: 0.75rem; font-family: ui-monospace, monospace; background: rgba(56, 189, 248, 0.14); color: var(--accent); padding: 0.2rem 0.55rem; border-radius: 999px; }}
    .grade-badge, .meta-badge {{
      font-size: 0.78rem;
      font-weight: 600;
      padding: 0.25rem 0.6rem;
      border-radius: 999px;
      background: rgba(52, 211, 153, 0.14);
      color: var(--green);
      white-space: nowrap;
    }}
    .tags {{ display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0.75rem 0; }}
    .tag {{ font-size: 0.75rem; padding: 0.2rem 0.5rem; border-radius: 6px; background: var(--surface-2); color: var(--accent); }}
    .tag-neutral {{ color: var(--muted); }}
    .tag-mono {{ font-family: ui-monospace, monospace; color: var(--muted); }}
    .budget-row {{ display: flex; justify-content: space-between; font-size: 0.82rem; color: var(--muted); margin: 0.6rem 0 0.35rem; }}
    .bar {{ height: 7px; background: var(--code-bg); border-radius: 999px; overflow: hidden; margin-bottom: 0.85rem; }}
    .bar-fill {{ height: 100%; background: linear-gradient(90deg, var(--green), var(--accent)); }}
    .cmd-box {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      background: var(--code-bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 0.55rem 0.75rem;
    }}
    .cmd-text {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.84rem; color: #e2e8f0; overflow-x: auto; white-space: nowrap; }}
    .copy-btn {{
      background: var(--surface-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 0.3rem 0.65rem;
      font-size: 0.78rem;
      cursor: pointer;
      flex-shrink: 0;
    }}
    .copy-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
    .card-foot {{ margin-top: 0.75rem; font-size: 0.84rem; }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    footer {{ text-align: center; margin-top: 3rem; color: var(--muted); font-size: 0.85rem; }}
    @media (max-width: 520px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>SkillVouch</h1>
      <p class="subtitle">Security auditor, context profiler, and commit-pinned registry for AI Agent Skills (<code>SKILL.md</code>) across Claude Code, Cursor, Gemini CLI, and Codex.</p>
      <div class="hero-box">
        <div class="hero-label">Scan your installed skills in 5 seconds</div>
        <div class="cmd-box">
          <code class="cmd-text">uvx skillvouch doctor</code>
          <button class="copy-btn" onclick="copyCmd(this)">Copy</button>
        </div>
      </div>
    </header>

    <section class="stats">
      <div class="stat"><div class="stat-val">{total_skills}</div><div class="stat-lbl">Verified Skills</div></div>
      <div class="stat"><div class="stat-val">{total_packs}</div><div class="stat-lbl">Domain Packs</div></div>
      <div class="stat"><div class="stat-val">{avg_tokens}</div><div class="stat-lbl">Avg Frontmatter Tokens</div></div>
      <div class="stat"><div class="stat-val">SHA-256</div><div class="stat-lbl">Tree-Pinned Integrity</div></div>
    </section>

    <div class="toolbar">
      <h2 style="margin:0;">Target Agent</h2>
      <div class="agent-picker" id="agentPicker">
        <button class="agent-btn active" onclick="setAgent('agents', this)">agents</button>
        <button class="agent-btn" onclick="setAgent('claude', this)">claude</button>
        <button class="agent-btn" onclick="setAgent('cursor', this)">cursor</button>
        <button class="agent-btn" onclick="setAgent('gemini', this)">gemini</button>
        <button class="agent-btn" onclick="setAgent('codex', this)">codex</button>
      </div>
    </div>

    <h2>Verified Domain Packs</h2>
    <div class="grid">{"".join(pack_cards)}</div>

    <h2>Verified Skills ({total_skills})</h2>
    <input id="q" placeholder="Filter skills by name, ID, pack, license, or repo..." oninput="filterCards()">
    <div class="grid" id="list">{"".join(skill_cards)}</div>

    <footer>
      <a href="https://github.com/skillvouch/skillvouch">GitHub</a> &middot;
      <a href="https://github.com/skillvouch/skillvouch/issues/new?template=submit-skill.yml">Submit a Skill</a> &middot;
      Apache-2.0
    </footer>
  </div>

  <script>
    function setAgent(agent, btn) {{
      document.querySelectorAll('.agent-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.querySelectorAll('.cmd-text[data-base]').forEach(el => {{
        el.textContent = el.dataset.base + ' --agent ' + agent;
      }});
    }}
    function copyCmd(btn) {{
      const text = btn.previousElementSibling.textContent;
      navigator.clipboard.writeText(text).then(() => {{
        const prev = btn.textContent;
        btn.textContent = 'Copied!';
        setTimeout(() => {{ btn.textContent = prev; }}, 1400);
      }});
    }}
    function filterCards() {{
      const q = document.getElementById('q').value.toLowerCase();
      document.querySelectorAll('.card').forEach(c => {{
        c.style.display = c.dataset.search.includes(q) ? '' : 'none';
      }});
    }}
  </script>
</body>
</html>
"""

Path("site").mkdir(exist_ok=True)
Path("site/index.html").write_text(page, encoding="utf-8")
print(f"Built site/index.html with {total_skills} skills and {total_packs} packs.")
