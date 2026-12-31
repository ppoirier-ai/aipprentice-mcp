#!/usr/bin/env python3
"""Generate the process guide pages from corpus/guides.json.

Same rule as the stack pages: the JSON is the source of truth, the HTML and the
markdown twins are outputs. Editing a page by hand guarantees it will contradict
the MCP within a week.

Writes:
  ../aipprentice/guides/<id>.html and .md
  a generated block inside ../aipprentice/guides/index.html
  knowledge/index.jsonl chunks (replacing this generator's own chunks)
  a generated block inside ../aipprentice/llms.txt
  new URLs into ../aipprentice/sitemap.xml
"""

from __future__ import annotations

import html
import json
import re
from datetime import date
from pathlib import Path

import build as B

ROOT = Path(__file__).parent
SITE = ROOT.parent / "aipprentice"
GUIDE_DIR = SITE / "guides"
KNOW = ROOT / "knowledge" / "index.jsonl"
BASE = "https://aipprentice.work"
TODAY = date.today().isoformat()

KIND_LABEL = {"paid": "Paid", "open-source": "Open source", "build": "Build it"}


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def head(title: str, desc: str, url: str, md_url: str) -> str:
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "headline": title,
                "description": desc,
                "datePublished": TODAY,
                "dateModified": TODAY,
                "author": {"@id": f"{BASE}/#founder"},
                "publisher": {"@id": f"{BASE}/#organization"},
                "mainEntityOfPage": url,
                "inLanguage": "en",
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{BASE}/"},
                    {"@type": "ListItem", "position": 2, "name": "Guides", "item": f"{BASE}/guides"},
                    {"@type": "ListItem", "position": 3, "name": title, "item": url},
                ],
            },
        ],
    }
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{esc(title)} | AIpprentice</title>
    <meta name="description" content="{esc(desc)}">
    <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">
    <link rel="canonical" href="{url}">
    <link rel="alternate" type="text/markdown" href="{md_url}">
    <link rel="icon" href="/favicon.ico" sizes="any">
    <link rel="icon" type="image/png" sizes="512x512" href="/assets/icon-512.png">
    <meta name="theme-color" content="#0a0a0f">
    <meta property="og:type" content="article">
    <meta property="og:site_name" content="AIpprentice Academy">
    <meta property="og:url" content="{url}">
    <meta property="og:title" content="{esc(title)}">
    <meta property="og:description" content="{esc(desc)}">
    <meta property="og:image" content="{BASE}/assets/og-aipprentice.png">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{esc(title)}">
    <meta name="twitter:image" content="{BASE}/assets/og-aipprentice.png">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap">
    <link rel="stylesheet" href="{B.CSS}">
    {B.GTAG}
    <script type="application/ld+json">
{json.dumps(ld, indent=2)}
    </script>
</head>
<body class="bg-[#0a0a0f] text-white">
{B.NAV}
"""


def chips(items: list[tuple[str, str]]) -> str:
    out = "".join(
        f'<span class="px-3 py-1 rounded-full bg-white/5 border border-white/10 text-xs text-gray-300">'
        f'<span class="text-gray-500">{esc(k)}:</span> {esc(v)}</span>'
        for k, v in items
    )
    return f'<div class="flex flex-wrap gap-2 mb-8">{out}</div>'


def step_html(step: dict) -> str:
    return f"""                <article class="glass-strong rounded-xl p-6">
                    <div class="flex items-baseline gap-3 mb-3">
                        <span class="text-cyan-300 font-bold text-xl">{step['n']}</span>
                        <h3 class="text-xl font-bold text-white">{esc(step['name'])}</h3>
                    </div>
                    <p class="text-gray-300 leading-relaxed mb-4">{esc(step['what'])}</p>
                    <div class="grid md:grid-cols-3 gap-4 text-sm">
                        <div><div class="text-xs uppercase tracking-widest text-cyan-300 mb-1">Artifact</div>
                            <div class="text-gray-400">{esc(step['artifact'])}</div></div>
                        <div><div class="text-xs uppercase tracking-widest text-cyan-300 mb-1">Time</div>
                            <div class="text-gray-400">{esc(step['time'])}</div></div>
                        <div><div class="text-xs uppercase tracking-widest text-rose-300 mb-1">Stop if</div>
                            <div class="text-gray-400">{esc(step['kill'])}</div></div>
                    </div>
                </article>"""


def decision_html(d: dict) -> str:
    return f"""                <article class="glass-strong rounded-xl p-6">
                    <h3 class="text-lg font-bold text-white mb-2">{esc(d['question'])}</h3>
                    <p class="text-gray-300 leading-relaxed mb-3">{esc(d['rule'])}</p>
                    <p class="text-sm text-gray-400"><span class="text-cyan-300">Cost of getting it wrong:</span> {esc(d['consequence'])}</p>
                </article>"""


def option_html(opt: dict) -> str:
    kind = opt["kind"]
    badge = {
        "paid": "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
        "open-source": "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
        "build": "bg-violet-500/15 text-violet-300 border-violet-500/30",
    }[kind]
    if kind == "build":
        rows = [("Effort", opt["effort"]), ("What breaks", opt["what_breaks"])]
        headline = f'Feasibility: {esc(opt["feasibility"])}'
    else:
        rows = [("Why", opt["why"]), ("Cost model", opt["cost_model"]), ("Hidden cost", opt["hidden_cost"])]
        headline = ""
    body = "".join(
        f'<div class="mb-2"><span class="text-xs uppercase tracking-widest text-gray-500">{esc(k)}</span>'
        f'<div class="text-sm text-gray-400">{esc(v)}</div></div>'
        for k, v in rows
    )
    return f"""                    <div class="rounded-lg border {badge} p-4">
                        <div class="text-xs uppercase tracking-widest mb-2">{esc(KIND_LABEL[kind])}</div>
                        <div class="font-semibold text-white mb-1">{esc(opt['pick'])}</div>
                        {f'<div class="text-xs text-gray-300 mb-2">{headline}</div>' if headline else ''}
                        {body}
                    </div>"""


def need_html(need: dict) -> str:
    options = "".join(option_html(o) for o in need["options"])
    return f"""            <div class="mb-10">
                <h3 class="text-lg font-bold text-white mb-4">{esc(need['need'])}</h3>
                <div class="grid md:grid-cols-3 gap-4 mb-4">
{options}
                </div>
                <p class="text-sm text-gray-300 border-l-2 border-cyan-500/60 pl-4">{esc(need['verdict'])}</p>
            </div>"""


def rubric_html(rubric: dict) -> str:
    tests = "".join(
        f"""                    <div class="mb-3">
                        <div class="text-sm font-semibold text-white">{esc(t['test'])}</div>
                        <div class="text-sm text-gray-400">{esc(t['reading'])}</div>
                    </div>"""
        for t in rubric.get("tests", [])
    )
    return f"""            <div class="glass-strong rounded-xl p-6 mb-8 border border-cyan-500/30">
                <h3 class="text-lg font-bold text-white mb-3">{esc(rubric.get('title', 'Can you clone it?'))}</h3>
{tests}
                <p class="text-sm text-cyan-200 mt-3">{esc(rubric.get('verdict_rule', ''))}</p>
            </div>"""


def page_html(g: dict, rubric: dict) -> str:
    url = f"{BASE}/guides/{g['id']}"
    md_url = f"{url}.md"
    desc = g["outcome"]
    steps = "\n".join(step_html(s) for s in g["steps"])
    decisions = "\n".join(decision_html(d) for d in g["decisions"])
    needs = "\n".join(need_html(n) for n in g["needs"])
    anti = "".join(f'<li class="mb-2">{esc(a)}</li>' for a in g["anti_patterns"])
    meta = chips([
        ("Function", g["function"]),
        ("Pipeline", g["pipeline"]),
        ("Stages", ", ".join(g["stages"])),
        ("Reviewed", g["reviewed"]),
        ("First result", g["time_to_first_result"]),
    ])
    return head(g["title"], desc, url, md_url) + f"""
<main class="max-w-4xl mx-auto px-4 pb-16">
    <nav class="text-xs text-gray-500 py-6" aria-label="Breadcrumb">
        <a href="/" class="hover:text-cyan-300">Home</a> / <a href="/guides" class="hover:text-cyan-300">Guides</a> / <span class="text-gray-400">{esc(g['title'])}</span>
    </nav>

    <h1 class="text-4xl md:text-5xl font-bold mb-4 leading-tight">{esc(g['title'])}</h1>
    <p class="text-lg text-gray-300 leading-relaxed mb-6">{esc(g['audience'])}</p>
    <p class="text-gray-400 leading-relaxed mb-8">{esc(g['outcome'])}</p>
    {meta}

    <section class="mb-14">
        <h2 class="text-2xl font-bold mb-6">The process</h2>
        <div class="space-y-4">
{steps}
        </div>
    </section>

    <section class="mb-14">
        <h2 class="text-2xl font-bold mb-6">Decisions that change the outcome</h2>
        <div class="space-y-4">
{decisions}
        </div>
    </section>

    <section class="mb-14">
        <h2 class="text-2xl font-bold mb-3">Buy it, self-host it, or build it</h2>
        <p class="text-gray-400 mb-6">Three options for each need, with what actually breaks. The clone column is a judgement against the rubric below, not a promise that a weekend of prompts replaces anything with a payment rail inside it.</p>
{rubric_html(rubric)}
{needs}
    </section>

    <section class="mb-14">
        <h2 class="text-2xl font-bold mb-4">What goes wrong</h2>
        <ul class="text-gray-300 list-disc pl-6 leading-relaxed">
            {anti}
        </ul>
    </section>

    <section class="glass-strong rounded-xl p-6 border border-cyan-500/30">
        <h2 class="text-xl font-bold mb-2">Ask your own agent instead of reading this</h2>
        <p class="text-gray-300 text-sm mb-3">The same guide is inside the MCP server, so Claude, Cursor or Codex can pull the steps, the decisions and the build-versus-buy comparison and apply them to your situation.</p>
        <a href="/#connect" class="inline-block px-5 py-2 rounded-lg bg-gradient-to-r from-cyan-500 to-purple-600 font-semibold text-white">Connect your LLM</a>
    </section>
</main>
{B.FOOTER}
</body>
</html>
"""


def page_md(g: dict, rubric: dict) -> str:
    lines = [f"# {g['title']}", "", f"_{g['pipeline']}_", "", g["audience"], "", g["outcome"], ""]
    lines += [
        f"- Function: {g['function']}",
        f"- Stages: {', '.join(g['stages'])}",
        f"- Reviewed: {g['reviewed']}",
        f"- Time to first result: {g['time_to_first_result']}",
        f"- Canonical: {BASE}/guides/{g['id']}",
        "",
        "## The process",
        "",
    ]
    for s in g["steps"]:
        lines += [
            f"### {s['n']}. {s['name']}",
            "",
            s["what"],
            "",
            f"- Artifact: {s['artifact']}",
            f"- Time: {s['time']}",
            f"- Stop if: {s['kill']}",
            "",
        ]
    lines += ["## Decisions that change the outcome", ""]
    for d in g["decisions"]:
        lines += [f"### {d['question']}", "", d["rule"], "", f"Cost of getting it wrong: {d['consequence']}", ""]
    lines += ["## Buy it, self-host it, or build it", "", rubric.get("verdict_rule", ""), ""]
    for t in rubric.get("tests", []):
        lines += [f"- {t['test']} {t['reading']}"]
    lines += [""]
    for n in g["needs"]:
        lines += [f"### {n['need']}", ""]
        for o in n["options"]:
            label = KIND_LABEL[o["kind"]]
            lines.append(f"- **{label}: {o['pick']}**")
            if o["kind"] == "build":
                lines.append(f"  - Feasibility: {o['feasibility']}, effort: {o['effort']}")
                lines.append(f"  - What breaks: {o['what_breaks']}")
            else:
                lines.append(f"  - Why: {o['why']}")
                lines.append(f"  - Cost model: {o['cost_model']}")
                lines.append(f"  - Hidden cost: {o['hidden_cost']}")
        lines += ["", f"Verdict: {n['verdict']}", ""]
    lines += ["## What goes wrong", ""]
    lines += [f"- {a}" for a in g["anti_patterns"]]
    lines += ["", f"Source: {BASE}/guides/{g['id']} | machine-readable: {BASE}/guides/{g['id']}.md", ""]
    return "\n".join(lines)


HUB_BEGIN = "<!-- generated:guides:begin -->"
HUB_END = "<!-- generated:guides:end -->"


def update_hub(guides: list[dict]) -> None:
    hub = GUIDE_DIR / "index.html"
    text = hub.read_text(encoding="utf-8")
    cards = "".join(
        f"""          <article class="glass-strong rounded-xl p-6">
            <div class="text-xs uppercase tracking-widest text-cyan-300 mb-2">{esc(g['function'])}</div>
            <h2 class="text-2xl font-bold text-white mb-2"><a href="/guides/{g['id']}" class="hover:text-cyan-300 transition-colors">{esc(g['title'])}</a></h2>
            <p class="text-gray-400 mb-3">{esc(g['audience'])}</p>
            <p class="text-sm text-gray-500">{len(g['steps'])} steps, reviewed {esc(g['reviewed'])}, first result in {esc(g['time_to_first_result'])}</p>
          </article>
"""
        for g in guides
    )
    block = f"""{HUB_BEGIN}
        <section class="mb-14">
          <h2 class="text-3xl font-bold mb-2">Process guides</h2>
          <p class="text-gray-400 mb-8">How the work actually gets done at one person, step by step, including which parts to buy and which to build. Not tool lists.</p>
          <div class="grid md:grid-cols-2 gap-4">
{cards}          </div>
        </section>
        {HUB_END}"""
    if HUB_BEGIN in text and HUB_END in text:
        text = re.sub(re.escape(HUB_BEGIN) + r".*?" + re.escape(HUB_END), block, text, flags=re.S)
    else:
        anchor = '        <h2 class="text-xl font-bold text-white mb-2">How we source these pages</h2>'
        assert anchor in text, "hub anchor not found"
        text = text.replace(anchor, block + "\n" + anchor, 1)
    hub.write_text(text, encoding="utf-8")


def update_llms(guides: list[dict]) -> None:
    p = SITE / "llms.txt"
    text = p.read_text(encoding="utf-8")
    begin, end = "<!-- generated:guides:begin -->", "<!-- generated:guides:end -->"
    items = "".join(
        f"- [{g['title']}]({BASE}/guides/{g['id']}): {g['outcome']} Pipeline: {g['pipeline']}. "
        f"{len(g['steps'])} steps with artifacts and stop conditions, plus a paid / open-source / build-your-own comparison for each need. "
        f"Machine-readable: {BASE}/guides/{g['id']}.md\n"
        for g in guides
    )
    block = f"{begin}\n\n## Process guides (generated from guides.json)\n\n{items}\n{end}"
    if begin in text and end in text:
        text = re.sub(re.escape(begin) + r".*?" + re.escape(end), block, text, flags=re.S)
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    p.write_text(text, encoding="utf-8")


def update_sitemap(guides: list[dict]) -> None:
    p = SITE / "sitemap.xml"
    text = p.read_text(encoding="utf-8")
    added = 0
    for g in guides:
        loc = f"{BASE}/guides/{g['id']}"
        if loc in text:
            continue
        entry = f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{TODAY}</lastmod>\n    <changefreq>weekly</changefreq>\n    <priority>0.8</priority>\n  </url>\n"
        text = text.replace("</urlset>", entry + "</urlset>", 1)
        added += 1
    p.write_text(text, encoding="utf-8")
    print(f"sitemap: {added} urls added")


def update_knowledge(guides: list[dict]) -> None:
    chunks = []
    if KNOW.exists():
        chunks = [json.loads(l) for l in KNOW.read_text(encoding="utf-8").splitlines() if l.strip()]
    ids = {g["id"] for g in guides}
    chunks = [c for c in chunks if c.get("slug") not in ids]
    for g in guides:
        url = f"{BASE}/guides/{g['id']}"
        for s in g["steps"]:
            chunks.append({
                "slug": g["id"], "title": f"{g['title']}: step {s['n']}, {s['name']}",
                "section": f"Step {s['n']}", "text": f"{s['what']} Artifact: {s['artifact']} Time: {s['time']} Stop if: {s['kill']}",
                "url": url, "md_url": f"{url}.md", "last_verified": g["reviewed"],
            })
        for d in g["decisions"]:
            chunks.append({
                "slug": g["id"], "title": f"{g['title']}: {d['question']}",
                "section": "Decision", "text": f"{d['rule']} Cost of getting it wrong: {d['consequence']}",
                "url": url, "md_url": f"{url}.md", "last_verified": g["reviewed"],
            })
        for n in g["needs"]:
            parts = []
            for o in n["options"]:
                if o["kind"] == "build":
                    parts.append(f"Build it: {o['pick']}. Feasibility {o['feasibility']}, effort {o['effort']}. What breaks: {o['what_breaks']}")
                else:
                    parts.append(f"{KIND_LABEL[o['kind']]}: {o['pick']}. {o['why']} Cost model: {o['cost_model']}. Hidden cost: {o['hidden_cost']}")
            chunks.append({
                "slug": g["id"], "title": f"{g['title']}: buy, self-host or build a {n['need'].lower()}",
                "section": "Buy versus build", "text": " | ".join(parts) + f" Verdict: {n['verdict']}",
                "url": url, "md_url": f"{url}.md", "last_verified": g["reviewed"],
            })
    KNOW.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in chunks) + "\n", encoding="utf-8")
    print(f"knowledge: {len(chunks)} chunks total")


def main() -> None:
    doc = json.loads((ROOT / "corpus" / "guides.json").read_text(encoding="utf-8"))
    guides = doc["guides"]
    rubric = doc.get("rubric", {})
    GUIDE_DIR.mkdir(parents=True, exist_ok=True)
    for g in guides:
        (GUIDE_DIR / f"{g['id']}.html").write_text(page_html(g, rubric), encoding="utf-8")
        (GUIDE_DIR / f"{g['id']}.md").write_text(page_md(g, rubric), encoding="utf-8")
        print(f"wrote guides/{g['id']}.html and .md")
    update_hub(guides)
    update_llms(guides)
    update_sitemap(guides)
    update_knowledge(guides)


if __name__ == "__main__":
    main()
