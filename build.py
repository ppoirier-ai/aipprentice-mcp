#!/usr/bin/env python3
"""Generate the site's stack pages and the MCP knowledge index from one corpus.

One source of truth: corpus/corpus.json plus pages.json (the page specs).
Outputs:
  ../aipprentice/stack/<slug>.html   SEO page
  ../aipprentice/stack/<slug>.md     markdown twin for LLM ingestion
  ../aipprentice/stack/index.html    hub
  knowledge/index.jsonl              chunks served by the MCP
  ../aipprentice/llms.txt            stack section refreshed between markers
"""

from __future__ import annotations

import html
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
SITE = ROOT.parent / "aipprentice"
OUT = SITE / "stack"
KNOW = ROOT / "knowledge"
PAGES_DIR = ROOT / "pages"
BASE = "https://aipprentice.work"
TODAY = date.today().isoformat()

CSS = "/assets/site.css?v=20261231a"
GTAG = """<script async src="https://www.googletagmanager.com/gtag/js?id=G-B0G6M3JYNZ"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
  gtag('config', 'G-B0G6M3JYNZ');
</script>"""

NAV = """    <header class="sticky top-0 z-50 backdrop-blur-md bg-[#0a0a0f]/70 border-b border-white/5">
        <nav class="max-w-6xl mx-auto flex items-center justify-between px-4 py-3" aria-label="Primary">
            <a href="/" class="font-bold tracking-tight text-white text-lg">AIpprentice<span class="gradient-text">.work</span></a>
            <div class="flex items-center gap-4 sm:gap-6 text-sm">
                <a href="/stack" class="text-cyan-300">Stack</a>
                <a href="/guides" class="text-gray-300 hover:text-cyan-300 transition-colors">Guides</a>
                <a href="/about" class="text-gray-300 hover:text-cyan-300 transition-colors">About</a>
                <a href="/#connect" class="px-4 py-2 rounded-lg bg-gradient-to-r from-cyan-500 to-purple-600 font-semibold text-white">Connect your LLM</a>
            </div>
        </nav>
    </header>"""

CONNECT_TEMPLATE = (ROOT / "templates" / "connect_box.html").read_text(encoding="utf-8")

FOOTER = """    <footer class="py-10 px-4 border-t border-gray-800 mt-16">
        <div class="max-w-3xl mx-auto text-sm text-gray-400 flex flex-wrap gap-x-6 gap-y-2 justify-center">
            <a href="/" class="hover:text-cyan-300">Home</a>
            <a href="/stack" class="hover:text-cyan-300">Stack</a>
            <a href="/guides" class="hover:text-cyan-300">Guides</a>
            <a href="/about" class="hover:text-cyan-300">About</a>
            <a href="/privacy" class="hover:text-cyan-300">Privacy</a>
            <a href="/llms.txt" class="hover:text-cyan-300">llms.txt</a>
        </div>
        <p class="text-center text-xs text-gray-500 mt-4">&copy; 2026 AIpprentice Academy. Tool guidance is editorial; some outbound links may pay a commission. Nothing here is legal, tax or accounting advice.</p>
    </footer>"""


def load() -> tuple[dict, dict]:
    corpus = json.loads((ROOT / "corpus" / "corpus.json").read_text(encoding="utf-8"))
    pages = json.loads((ROOT / "pages.json").read_text(encoding="utf-8"))
    return corpus, pages


def country_label(tool: dict) -> str:
    return ", ".join("Global" if c == "global" else c for c in tool["countries"])


def mcp_label(tool: dict) -> str:
    return {
        "known": "Official MCP",
        "community": "Community MCP",
        "unknown": "No known MCP",
    }.get(tool["mcp_server"], "No known MCP")


def tool_card(tool: dict, country: str | None = None) -> str:
    reason = (tool.get("country_notes") or {}).get(country or "") or tool["best_for"]
    return f"""                <article class="glass-strong rounded-xl p-6">
                    <div class="flex flex-wrap items-baseline gap-3 mb-2">
                        <h3 class="text-xl font-bold text-white">{html.escape(tool['name'])}</h3>
                        <span class="text-xs uppercase tracking-wide text-cyan-300">{html.escape(tool['category'])}</span>
                    </div>
                    <p class="text-gray-300 leading-relaxed mb-3">{html.escape(reason)}</p>
                    <p class="text-sm text-gray-400 mb-2"><strong class="text-white">Where it works:</strong> {html.escape(country_label(tool))}</p>
                    <p class="text-sm text-gray-400 mb-2"><strong class="text-white">Pricing model:</strong> {html.escape(tool['pricing_model'])}{' (free tier)' if tool['free_tier'] else ''}</p>
                    <p class="text-sm text-gray-400 mb-2"><strong class="text-white">Agent access:</strong> {html.escape(mcp_label(tool))}{f' (<a class="text-cyan-300 underline underline-offset-2" href="{html.escape(tool["mcp_source"])}" rel="noopener">source</a>)' if tool.get("mcp_source") else ''}</p>
                    <p class="text-sm text-gray-400 mb-2"><strong class="text-white">Cautions:</strong> {html.escape(tool['cautions'])}</p>
                    <p class="text-xs text-gray-500 mt-3">Verified {tool['last_verified']} &middot; confidence {tool['confidence']}</p>
                </article>"""


def table(tools: list[dict]) -> str:
    rows = "\n".join(
        f"""                    <tr class="border-b border-white/5">
                        <td class="py-3 pr-4 font-semibold text-white">{html.escape(t['name'])}</td>
                        <td class="py-3 pr-4">{html.escape(t['category'])}</td>
                        <td class="py-3 pr-4">{html.escape(country_label(t))}</td>
                        <td class="py-3 pr-4">{html.escape(mcp_label(t))}</td>
                        <td class="py-3 pr-4">{html.escape(', '.join(t.get('stages', [])))}</td>
                    </tr>"""
        for t in tools
    )
    return f"""            <div class="overflow-x-auto">
                <table class="w-full text-sm text-left border-collapse">
                    <thead>
                        <tr class="text-white border-b border-white/10">
                            <th class="py-3 pr-4 font-semibold">Tool</th>
                            <th class="py-3 pr-4 font-semibold">Category</th>
                            <th class="py-3 pr-4 font-semibold">Countries</th>
                            <th class="py-3 pr-4 font-semibold">Agent access</th>
                            <th class="py-3 pr-4 font-semibold">Stages</th>
                        </tr>
                    </thead>
                    <tbody class="text-gray-300">
{rows}
                    </tbody>
                </table>
            </div>"""


def build_page(spec: dict, corpus: dict, knowledge: list[dict]) -> str:
    slug = spec["slug"]
    url = f"{BASE}/stack/{slug}"
    cats = spec["categories"]
    tools = [t for t in corpus["tools"] if t["category"] in cats]
    faq = spec["faq"]
    CONNECT_BOX = CONNECT_TEMPLATE.replace("__TOPIC__", cats[0].replace("-", " "))

    faq_html = "\n".join(
        f"""                <article class="glass-strong rounded-xl p-6">
                    <h3 class="text-xl font-bold text-white mb-2">{html.escape(item['q'])}</h3>
                    <p class="text-gray-300 leading-relaxed">{html.escape(item['a'])}</p>
                </article>"""
        for item in faq
    )

    if slug == "one-person-company-stack":
        blocks = []
        for pb in corpus["playbooks"]:
            wanted = pb["tools_that_matter"]
            picks = []
            for cat in wanted:
                cands = [t for t in corpus["tools"] if t["category"] == cat]
                fit = [t for t in cands if pb["stage"] in t.get("stages", [])]
                if fit:
                    picks.append(sorted(fit, key=lambda t: t["confidence"] != "high")[0])
            cards = "\n".join(tool_card(t) for t in picks)
            blocks.append(
                f"""            <div class="mb-14">
                <h3 class="text-2xl font-bold text-white mb-2">{html.escape(pb['name'])}</h3>
                <p class="text-gray-400 mb-6">{html.escape(pb['decision'])}</p>
                <div class="grid md:grid-cols-2 gap-6 mb-6">
{cards}
                </div>
                <div class="glass rounded-xl p-6">
                    <p class="text-white font-semibold mb-2">Kill criteria</p>
                    <p class="text-gray-300">{html.escape(pb['kill_criteria'])}</p>
                </div>
            </div>"""
            )
        body = "\n".join(blocks)
    else:
        cards = "\n".join(tool_card(t) for t in tools)
        body = f"""            <div class="grid md:grid-cols-2 gap-6 mb-12">
{cards}
            </div>
            <h2 class="text-2xl font-bold text-white mb-4">Side by side</h2>
{table(tools)}"""

    jsonld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Article",
                "headline": spec["title"],
                "description": spec["description"],
                "datePublished": TODAY,
                "dateModified": TODAY,
                "author": {"@id": f"{BASE}/#founder"},
                "publisher": {"@id": f"{BASE}/#organization"},
                "mainEntityOfPage": {"@type": "WebPage", "@id": url},
                "about": cats,
            },
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": i["q"],
                        "acceptedAnswer": {"@type": "Answer", "text": i["a"]},
                    }
                    for i in faq
                ],
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{BASE}/"},
                    {"@type": "ListItem", "position": 2, "name": "Stack", "item": f"{BASE}/stack"},
                    {"@type": "ListItem", "position": 3, "name": spec["h1"], "item": url},
                ],
            },
        ],
    }

    knowledge.append(
        {
            "slug": slug,
            "url": url,
            "md_url": f"{url}.md",
            "title": spec["title"],
            "keyword": spec["keyword"],
            "section": "answer",
            "text": spec["answer"],
            "last_verified": TODAY,
        }
    )
    for t in tools:
        knowledge.append(
            {
                "slug": slug,
                "url": url,
                "md_url": f"{url}.md",
                "title": f"{t['name']} ({t['category']})",
                "section": "tool",
                "text": (
                    f"{t['name']} is a {t['category']} tool available in {country_label(t)}. "
                    f"Best for: {t['best_for']} Pricing model: {t['pricing_model']}. "
                    f"Free tier: {'yes' if t['free_tier'] else 'no'}. Self-host: {'yes' if t['self_host'] else 'no'}. "
                    f"Agent access: {mcp_label(t)}. Cautions: {t['cautions']} "
                    f"Stages: {', '.join(t.get('stages', []))}."
                ),
                "last_verified": t["last_verified"],
            }
        )
    for i in faq:
        knowledge.append(
            {
                "slug": slug,
                "url": url,
                "md_url": f"{url}.md",
                "title": spec["title"],
                "section": "faq",
                "text": f"{i['q']} {i['a']}",
                "last_verified": TODAY,
            }
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html.escape(spec['title'])}</title>
    <meta name="description" content="{html.escape(spec['description'])}">
    <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">
    <link rel="canonical" href="{url}">
    <link rel="alternate" type="text/markdown" href="{url}.md">
    <link rel="icon" href="/favicon.ico" sizes="any">
    <link rel="icon" type="image/png" sizes="512x512" href="/assets/icon-512.png">
    <meta name="theme-color" content="#0a0a0f">
    <meta property="og:type" content="article">
    <meta property="og:site_name" content="AIpprentice Academy">
    <meta property="og:url" content="{url}">
    <meta property="og:title" content="{html.escape(spec['h1'])}">
    <meta property="og:description" content="{html.escape(spec['description'])}">
    <meta property="og:image" content="{BASE}/assets/og-aipprentice.png">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{html.escape(spec['h1'])}">
    <meta name="twitter:image" content="{BASE}/assets/og-aipprentice.png">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap">
    <link rel="stylesheet" href="{CSS}">
    <script>document.documentElement.classList.add('js');</script>
    <script type="application/ld+json">
{json.dumps(jsonld, indent=2)}
    </script>
{GTAG}
</head>
<body class="text-gray-100">
{NAV}
    <main id="main" class="px-4 py-12">
        <article class="max-w-3xl mx-auto">
            <nav aria-label="Breadcrumb" class="text-xs text-gray-500 mb-6">
                <a href="/" class="hover:text-cyan-300">Home</a> <span aria-hidden="true">/</span>
                <a href="/stack" class="hover:text-cyan-300">Stack</a> <span aria-hidden="true">/</span>
                <span>{html.escape(spec['h1'])}</span>
            </nav>
            <h1 class="text-4xl md:text-5xl font-bold leading-tight mb-4">{html.escape(spec['h1'])}</h1>
            <p class="text-sm text-gray-400 mb-8">By Patrick Poirier, reviewed {TODAY}. Every tool entry links its own source. Guidance is editorial, never paid placement. <a href="{slug}.md" class="text-cyan-300 underline underline-offset-2">Machine-readable version</a>.</p>
            <div class="answer-capsule mb-10">
                <h2 class="text-xl font-bold text-white mb-2">The short answer</h2>
                <p class="text-gray-200 leading-relaxed">{html.escape(spec['answer'])}</p>
            </div>
{CONNECT_BOX}{body}
            <section class="mt-14">
                <h2 class="text-2xl font-bold text-white mb-4">Questions</h2>
                <div class="space-y-4">
{faq_html}
                </div>
            </section>
            <section class="answer-capsule mt-10">
                <h2 class="text-2xl font-bold text-white mb-2">Wrong country, or a tool we have not covered?</h2>
                <p class="text-gray-200 leading-relaxed mb-4">The corpus is re-verified every week and corrections are welcome. If your case is not covered, ask your connected agent first, then book a 30-minute call with the operator.</p>
                <a class="btn-primary glow glow-hover" href="/#consultation">Book a 30-minute call</a>
            </section>
        </article>
    </main>
{FOOTER}
</body>
</html>
"""


def build_markdown(spec: dict, corpus: dict) -> str:
    cats = spec["categories"]
    tools = [t for t in corpus["tools"] if t["category"] in cats]
    lines = [
        "---",
        f"title: {spec['title']}",
        f"description: {spec['description']}",
        f"url: {BASE}/stack/{spec['slug']}",
        f"keyword: {spec['keyword']}",
        f"last_verified: {TODAY}",
        "---",
        "",
        f"# {spec['h1']}",
        "",
        "## The short answer",
        "",
        spec["answer"],
        "",
        "## Tools",
        "",
    ]
    for t in tools:
        lines += [
            f"### {t['name']} ({t['category']})",
            f"- Works in: {country_label(t)}",
            f"- Best for: {t['best_for']}",
            f"- Pricing model: {t['pricing_model']}",
            f"- Free tier: {'yes' if t['free_tier'] else 'no'} | Self-host: {'yes' if t['self_host'] else 'no'}",
            f"- Agent access: {mcp_label(t)}",
            f"- Cautions: {t['cautions']}",
            f"- Stages: {', '.join(t.get('stages', []))}",
            f"- Last verified: {t['last_verified']}",
            "",
        ]
    lines += ["## Questions", ""]
    for i in spec["faq"]:
        lines += [f"**{i['q']}**", "", i["a"], ""]
    return "\n".join(lines)


def build_hub(specs: list[dict]) -> str:
    cards = "\n".join(
        f"""        <article class="glass-strong rounded-xl p-6">
            <h2 class="text-2xl font-bold text-white mb-2"><a href="/stack/{s['slug']}" class="hover:text-cyan-300 transition-colors">{html.escape(s['h1'])}</a></h2>
            <p class="text-gray-300 leading-relaxed">{html.escape(s['description'])}</p>
            <p class="text-sm text-gray-500 mt-3">Reviewed {TODAY}</p>
        </article>"""
        for s in specs
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Tool guidance for one-person businesses | AIpprentice</title>
    <meta name="description" content="Which tools a company of one actually needs, by country and by stage. Verified dates, cautions and agent support, generated from one corpus that AI agents can query directly.">
    <meta name="robots" content="index, follow, max-image-preview:large">
    <link rel="canonical" href="{BASE}/stack">
    <link rel="icon" href="/favicon.ico" sizes="any">
    <meta name="theme-color" content="#0a0a0f">
    <meta property="og:type" content="website">
    <meta property="og:url" content="{BASE}/stack">
    <meta property="og:title" content="Tool guidance for one-person businesses">
    <meta property="og:description" content="Which tools a company of one actually needs, by country and stage.">
    <meta property="og:image" content="{BASE}/assets/og-aipprentice.png">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap">
    <link rel="stylesheet" href="{CSS}">
{GTAG}
</head>
<body class="text-gray-100">
{NAV}
    <main id="main" class="px-4 py-14">
        <div class="max-w-3xl mx-auto">
            <h1 class="text-4xl md:text-5xl font-bold leading-tight mb-4">Tool guidance for a company of one</h1>
            <div class="answer-capsule mb-12">
                <p class="text-gray-200 leading-relaxed">Every page here is generated from one corpus, so a human can read it and an AI agent can query the same facts over MCP. Guidance is dated, cautions are included, and no placement is paid.</p>
            </div>
            <div class="space-y-6">
{cards}
            </div>
        </div>
    </main>
{FOOTER}
</body>
</html>
"""


def update_llms(pages_out: list[dict]) -> None:
    llms = SITE / "llms.txt"
    text = llms.read_text(encoding="utf-8") if llms.exists() else "# AIpprentice Academy\n"
    begin, end = "<!-- generated:stack:begin -->", "<!-- generated:stack:end -->"
    block = [begin, "", "## Tool and stack guides (generated from the corpus)", ""]
    for p in pages_out:
        block.append(f"- [{p['h1']}]({BASE}/stack/{p['slug']}): {p['description']} Machine-readable: {BASE}/stack/{p['slug']}.md")
    block += ["", f"- All stack guides: {BASE}/stack", "", end]
    block_text = "\n".join(block)
    if begin in text and end in text:
        head = text.split(begin)[0]
        tail = text.split(end)[1]
        text = head + block_text + tail
    else:
        text = text.rstrip() + "\n\n" + block_text + "\n"
    llms.write_text(text, encoding="utf-8")


HOME_FAQ = [
    (
        "What is the AIpprentice corpus?",
        "A structured, dated record of which tools fit a one-person business, in which country, at which stage: pricing models, regional editions, agent support, cautions and the local quirks. It is public, machine-readable, and re-verified every week.",
    ),
    (
        "How do I connect it to my LLM?",
        "Clone the repository, install one Python package, register the server with your MCP client (Claude Desktop, Claude Code, Cursor or Codex), then restart the client. Two minutes, no account and no key.",
    ),
    (
        "Why use an agent instead of reading the pages?",
        "Because the answer depends on three variables at once: your country, your stage and your business model. An agent holds all three and asks the corpus directly, which is faster and less error-prone than reading four guides written for a different market.",
    ),
    (
        "Is this sponsored?",
        "No. Recommendation logic does not read commissions, every tool entry links its own source, and pages say so in the byline. Some outbound links may pay a commission, which is disclosed where it applies.",
    ),
    (
        "How often is the data updated?",
        "A verification pass runs every week: it re-reads vendor pricing and documentation pages, changes a field only when it has a source, and re-publishes the pages with a new review date.",
    ),
]


def build_home(corpus: dict, specs: list[dict]) -> str:
    template = (ROOT / "templates" / "home.html").read_text(encoding="utf-8")
    consultation = (ROOT / "templates" / "consultation.html").read_text(encoding="utf-8")

    counts = [
        (len(corpus["tools"]), "tools documented"),
        (len(corpus["meta"]["countries"]), "countries"),
        (len(corpus["playbooks"]), "stages covered"),
        ("Weekly", "re-verification"),
    ]
    counts_html = "\n".join(
        f"""                    <div class="glass rounded-xl p-5">
                        <p class="text-3xl font-bold gradient-text">{html.escape(str(n))}</p>
                        <p class="text-sm text-gray-400 mt-1">{html.escape(label)}</p>
                    </div>"""
        for n, label in counts
    )

    by_cat: dict[str, list[str]] = {}
    for tool in corpus["tools"]:
        by_cat.setdefault(tool["category"], []).append(tool["name"])
    labels = {
        "accounting": "Accounting",
        "crm": "CRM",
        "outreach": "Outreach",
        "automation": "Automation",
        "payments": "Payments",
        "workspace": "Workspace and context",
    }
    cats_html = "\n".join(
        f"""                    <article class="glass-strong rounded-xl p-6">
                        <h3 class="text-lg font-bold text-white mb-2">{html.escape(labels.get(cat, cat.title()))}</h3>
                        <p class="text-gray-300 text-sm mb-3">{html.escape(", ".join(sorted(names)))}</p>
                        <p class="text-xs text-gray-500">{len(names)} documented</p>
                    </article>"""
        for cat, names in sorted(by_cat.items())
    )

    guides_html = "\n".join(
        f"""                    <article class="glass-strong rounded-xl p-6">
                        <h3 class="text-xl font-bold text-white mb-2"><a href="/stack/{spec['slug']}" class="hover:text-cyan-300 transition-colors">{html.escape(spec['h1'])}</a></h3>
                        <p class="text-gray-300 text-sm leading-relaxed mb-3">{html.escape(spec['description'])}</p>
                        <p class="text-xs text-gray-500">Reviewed {TODAY} &middot; <a href="/stack/{spec['slug']}.md" class="text-cyan-300 underline underline-offset-2">markdown</a></p>
                    </article>"""
        for spec in specs
    )

    faq_html = "\n".join(
        f"""                    <article class="glass-strong rounded-xl p-6">
                        <h3 class="text-lg font-bold text-white mb-2">{html.escape(q)}</h3>
                        <p class="text-gray-300 leading-relaxed">{html.escape(a)}</p>
                    </article>"""
        for q, a in HOME_FAQ
    )

    jsonld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "EducationalOrganization",
                "@id": f"{BASE}/#organization",
                "name": "AIpprentice Academy",
                "url": f"{BASE}/",
                "description": "An operator corpus for one-person businesses, published as pages and served to AI agents over MCP.",
            },
            {
                "@type": "WebSite",
                "@id": f"{BASE}/#website",
                "url": f"{BASE}/",
                "name": "AIpprentice",
                "publisher": {"@id": f"{BASE}/#organization"},
            },
            {
                "@type": "Service",
                "name": "Operator corpus for one-person businesses",
                "provider": {"@id": f"{BASE}/#organization"},
                "serviceType": "Tool selection and stage guidance for companies of one",
                "areaServed": corpus["meta"]["countries"],
                "description": "Which tools fit a one-person business by country and stage, available as read pages and as an MCP server an AI agent can query.",
            },
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
                    for q, a in HOME_FAQ
                ],
            },
        ],
    }

    title = "Operator corpus for a company of one | AIpprentice"
    description = (
        "Which tools fit a one-person business by country and stage, dated and sourced, "
        "served to Claude, Cursor or Codex over MCP so your agent can answer instead of you reading."
    )

    out = template
    for token, value in {
        "__TITLE__": html.escape(title),
        "__DESCRIPTION__": html.escape(description),
        "__JSONLD__": json.dumps(jsonld, indent=2),
        "__GTAG__": GTAG,
        "__CONNECT_BOX__": CONNECT_TEMPLATE.replace("__TOPIC__", "CRM"),
        "__COUNTS__": counts_html,
        "__CATEGORIES__": cats_html,
        "__GUIDES__": guides_html,
        "__FAQ_HTML__": faq_html,
        "__CONSULTATION__": consultation,
    }.items():
        out = out.replace(token, value)
    return out


def main() -> None:
    corpus, pages = load()
    OUT.mkdir(parents=True, exist_ok=True)
    KNOW.mkdir(parents=True, exist_ok=True)
    knowledge: list[dict] = []
    specs = pages["pages"]
    for spec in specs:
        (OUT / f"{spec['slug']}.html").write_text(build_page(spec, corpus, knowledge), encoding="utf-8")
        md = build_markdown(spec, corpus)
        (OUT / f"{spec['slug']}.md").write_text(md, encoding="utf-8")
        PAGES_DIR.mkdir(parents=True, exist_ok=True)
        (PAGES_DIR / f"{spec['slug']}.md").write_text(md, encoding="utf-8")
    (OUT / "index.html").write_text(build_hub(specs), encoding="utf-8")
    with (KNOW / "index.jsonl").open("w", encoding="utf-8") as fh:
        for row in knowledge:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    (SITE / "index.html").write_text(build_home(corpus, specs), encoding="utf-8")
    update_llms(specs)
    print(f"pages: {len(specs)} | knowledge chunks: {len(knowledge)} | out: {OUT}")


if __name__ == "__main__":
    main()
