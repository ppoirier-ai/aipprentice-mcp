#!/usr/bin/env python3
"""AIpprentice operator corpus, served over MCP.

Design rule: the corpus is the single source of truth. Pages on the site are
renderings of it, and this server is the machine interface to the same data.
Nothing here invents a price or a fact that is not in corpus/corpus.json.

Run (stdio, for Claude Desktop / Cursor / Claude Code):
    python3 server.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

CORPUS_PATH = Path(__file__).parent / "corpus" / "corpus.json"

server = MCPServer(
    name="aipprentice",
    version="0.1.0",
    instructions=(
        "Decision support for one-person businesses. Use recommend_stack before a founder "
        "chooses tools, get_playbook for stage-specific steps and kill criteria, and "
        "search_corpus for anything else. Data is dated: quote last_verified when it matters, "
        "and never present a pricing model as a verified price."
    ),
)


def _corpus() -> dict[str, Any]:
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def _country_match(tool: dict[str, Any], country: str | None) -> bool:
    if not country:
        return True
    countries = [c.upper() for c in tool.get("countries", [])]
    return country.upper() in countries or "GLOBAL" in countries


def _slim(tool: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": tool["id"],
        "name": tool["name"],
        "category": tool["category"],
        "countries": tool["countries"],
        "stages": tool.get("stages", []),
        "pricing_model": tool["pricing_model"],
        "free_tier": tool["free_tier"],
        "self_host": tool["self_host"],
        "mcp_server": tool["mcp_server"],
        "mcp_source": tool.get("mcp_source"),
        "best_for": tool["best_for"],
        "cautions": tool["cautions"],
        "confidence": tool["confidence"],
        "last_verified": tool["last_verified"],
    }


def _country_reason(tool: dict[str, Any], country: str | None) -> str | None:
    if not country:
        return None
    return (tool.get("country_notes") or {}).get(country.upper())


@server.tool(
    description=(
        "Search the operator corpus for tools matching a free-text query, optionally filtered "
        "by country (US, GB, CA, AU) and category (accounting, crm, outreach, automation, "
        "payments, workspace). Returns best_for, cautions and whether an MCP server exists."
    )
)
def search_corpus(
    query: str = "",
    country: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    data = _corpus()
    q = (query or "").lower().strip()
    hits = []
    for tool in data["tools"]:
        if not _country_match(tool, country):
            continue
        if category and tool["category"] != category.lower():
            continue
        haystack = " ".join(
            str(tool.get(k, ""))
            for k in ("name", "category", "best_for", "cautions", "pricing_model")
        ).lower()
        if q and q not in haystack:
            continue
        hits.append(_slim(tool))
    return {
        "query": query,
        "country": country,
        "category": category,
        "count": len(hits),
        "results": hits,
        "note": "Pricing is a model, not a verified number. Confirm per country before quoting a price.",
    }


@server.tool(
    description=(
        "Recommend a starting stack for a niche and country at a given stage "
        "(0-to-1, 1-to-10, 10-to-100). Returns one recommended tool per required category, "
        "what to skip for now, and the stage playbook to run alongside it."
    )
)
def recommend_stack(
    niche: str,
    country: str,
    stage: str = "0-to-1",
    prefer_free_or_self_host: bool = False,
) -> dict[str, Any]:
    data = _corpus()
    playbook = next((p for p in data["playbooks"] if p["stage"] == stage), None)
    if playbook is None:
        return {
            "error": f"unknown stage '{stage}'",
            "valid_stages": [p["stage"] for p in data["playbooks"]],
        }

    wanted = playbook.get("tools_that_matter", [])
    picks: list[dict[str, Any]] = []
    gaps: list[str] = []

    for category in wanted:
        candidates = [
            t
            for t in data["tools"]
            if t["category"] == category and _country_match(t, country)
        ]
        if not candidates:
            gaps.append(
                f"No corpus coverage for '{category}' in {country}. Treat as unknown, not as none available."
            )
            continue
        stage_fit = [t for t in candidates if stage in t.get("stages", [])]
        if stage_fit:
            candidates = stage_fit
        else:
            gaps.append(
                f"No tool in '{category}' is tagged for {stage}; showing best available and flagging the mismatch."
            )
        if prefer_free_or_self_host:
            candidates.sort(
                key=lambda t: (
                    country.upper() not in [c.upper() for c in t.get("primary_markets", [])],
                    not t["free_tier"],
                    not t["self_host"],
                )
            )
        else:
            candidates.sort(
                key=lambda t: (
                    country.upper() not in [c.upper() for c in t.get("primary_markets", [])],
                    t["confidence"] != "high",
                    not t["free_tier"],
                )
            )
        chosen = candidates[0]
        entry = {
            "category": category,
            "tool": chosen["name"],
            "why": _country_reason(chosen, country) or chosen["best_for"],
            "cautions": chosen["cautions"],
            "mcp_server": chosen["mcp_server"],
            "last_verified": chosen["last_verified"],
        }
        if len(candidates) > 1:
            entry["alternatives"] = [t["name"] for t in candidates[1:3]]
        picks.append(entry)

    return {
        "niche": niche,
        "country": country.upper(),
        "stage": stage,
        "stack": picks,
        "gaps": gaps,
        "playbook": playbook,
        "disclosure": "Tool recommendations are editorial. Some links on the site may pay a commission; the recommendation logic does not read commissions.",
    }


@server.tool(
    description=(
        "Compare two or more tools side by side across country coverage, pricing model, free tier, "
        "self-hosting, MCP availability and cautions. Accepts ids or names."
    )
)
def compare_tools(names: list[str]) -> dict[str, Any]:
    data = _corpus()
    keyed = {t["id"]: t for t in data["tools"]}
    keyed.update({t["name"].lower(): t for t in data["tools"]})
    found, missing = [], []
    for raw in names:
        tool = keyed.get(raw.strip().lower()) or keyed.get(raw.strip())
        if tool:
            found.append(_slim(tool))
        else:
            missing.append(raw)
    return {
        "compared": found,
        "not_found": missing,
        "coverage_gap_note": "Tools missing here are not in the corpus yet, which is not a judgement on them.",
    }


@server.tool(
    description=(
        "Return the playbook for a stage: the decision being made, the evidence required, the steps, "
        "the kill criteria, and which tool categories matter."
    )
)
def get_playbook(stage: str) -> dict[str, Any]:
    data = _corpus()
    for p in data["playbooks"]:
        if p["stage"] == stage:
            return p
    return {
        "error": f"unknown stage '{stage}'",
        "valid_stages": [p["stage"] for p in data["playbooks"]],
    }


@server.tool(
    description="What the corpus currently covers: countries, niches, categories, tool count, freshness."
)
def list_coverage() -> dict[str, Any]:
    data = _corpus()
    by_cat: dict[str, int] = {}
    for t in data["tools"]:
        by_cat[t["category"]] = by_cat.get(t["category"], 0) + 1
    return {
        "version": data["meta"]["version"],
        "generated": data["meta"]["generated"],
        "countries": data["meta"]["countries"],
        "niches": data["meta"]["niches"],
        "tools": len(data["tools"]),
        "categories": by_cat,
        "stages": [p["stage"] for p in data["playbooks"]],
        "honesty_rules": [
            "Pricing is a model until verified per country and tagged with a date.",
            "A missing tool means no coverage, not a negative review.",
            "Corrections are welcome and get a new last_verified date.",
        ],
    }


KNOWLEDGE_PATH = Path(__file__).parent / "knowledge" / "index.jsonl"


def _chunks() -> list[dict[str, Any]]:
    if not KNOWLEDGE_PATH.exists():
        return []
    return [json.loads(line) for line in KNOWLEDGE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]


def _query_terms(query: str) -> list[str]:
    """Words plus a crude stem, so 'invoicing' still finds 'invoice'."""
    words = [w for w in re.findall(r"[a-z0-9]+", (query or "").lower()) if len(w) > 2]
    terms: list[str] = []
    for word in words:
        terms.append(word)
        for suffix in ("ing", "ers", "er", "ed", "es", "s"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 4:
                terms.append(word[: -len(suffix)])
                break
    return terms


@server.tool(
    description=(
        "Search the published stack pages and tool facts as text. Use this when the question is about "
        "why a specific tool fits a country, niche or stage, or when the user asks something the "
        "structured tools do not cover. Returns the matching passage, the page URL it came from, and the "
        "markdown twin URL so the answer can be cited verbatim."
    )
)
def search_knowledge(query: str, limit: int = 5) -> dict[str, Any]:
    terms = _query_terms(query)
    rows = []
    for chunk in _chunks():
        text = chunk["text"].lower()
        score = 0
        for term in terms:
            score += len(re.findall(rf"\b{re.escape(term)}", text))
        if score:
            rows.append((score, chunk))
    rows.sort(key=lambda r: -r[0])
    seen: set[tuple[str, str]] = set()
    deduped = []
    for score, chunk in rows:
        key = (chunk["title"], chunk["text"][:90])
        if key in seen:
            continue
        seen.add(key)
        deduped.append((score, chunk))
    rows = deduped
    return {
        "query": query,
        "matches": [
            {
                "title": c["title"],
                "section": c["section"],
                "passage": c["text"],
                "url": c["url"],
                "markdown": c["md_url"],
                "last_verified": c["last_verified"],
            }
            for _, c in rows[: max(1, min(limit, 20))]
        ],
        "note": "Quote last_verified when the answer depends on currency of the data.",
    }


@server.tool(
    description="Return the full machine-readable markdown of a published page by slug, for quoting or summarising."
)
def get_page(slug: str) -> dict[str, Any]:
    path = Path(__file__).parent / "pages" / f"{slug}.md"
    if not path.exists():
        path = Path(__file__).parent.parent / "aipprentice" / "stack" / f"{slug}.md"
    if not path.exists():
        path = Path(__file__).parent.parent / "aipprentice" / "guides" / f"{slug}.md"
    if not path.exists():
        slugs = sorted({c["slug"] for c in _chunks()})
        return {"error": f"unknown slug '{slug}'", "available": slugs}
    return {
        "slug": slug,
        "markdown": path.read_text(encoding="utf-8"),
        "url": f"https://aipprentice.work/stack/{slug}",
    }


# ---------------------------------------------------------------- process guides
#
# Guides answer "how do I run this", tools answer "which one do I pick". The
# build-vs-buy tool exists because the honest answer to most solo software
# questions is now "three options, here is what breaks in each".

GUIDES_PATH = Path(__file__).parent / "corpus" / "guides.json"


def _guides_doc() -> dict[str, Any]:
    if not GUIDES_PATH.exists():
        return {"guides": [], "rubric": {}}
    return json.loads(GUIDES_PATH.read_text(encoding="utf-8"))


@server.tool(
    description=(
        "List the process guides: marketing, sales and software playbooks written for a one-person "
        "business. Each guide names the pipeline it serves, the steps, the artifact each step produces "
        "and the condition that should stop it. Use this before recommending tools, because the right "
        "tool depends on the process the person is actually running."
    )
)
def list_guides() -> dict[str, Any]:
    doc = _guides_doc()
    return {
        "guides": [
            {
                "id": g["id"],
                "title": g["title"],
                "function": g["function"],
                "pipeline": g["pipeline"],
                "stages": g.get("stages", []),
                "steps": len(g.get("steps", [])),
                "time_to_first_result": g.get("time_to_first_result"),
                "url": f"https://aipprentice.work/guides/{g['id']}",
                "markdown": f"https://aipprentice.work/guides/{g['id']}.md",
            }
            for g in doc.get("guides", [])
        ],
        "note": "Guides explain the process. Tools come after the process is chosen.",
    }


@server.tool(
    description=(
        "Return one full process guide by id: every step with its artifact, time and kill criteria, the "
        "decisions that change the outcome, the paid / open-source / build-your-own comparison for each "
        "need, and the anti-patterns. Cite the markdown URL when quoting."
    )
)
def get_guide(guide_id: str) -> dict[str, Any]:
    doc = _guides_doc()
    for g in doc.get("guides", []):
        if g["id"] == guide_id:
            out = dict(g)
            out["url"] = f"https://aipprentice.work/guides/{guide_id}"
            out["markdown"] = f"https://aipprentice.work/guides/{guide_id}.md"
            out["rubric"] = doc.get("rubric", {})
            return out
    return {"error": f"unknown guide '{guide_id}'", "available": [g["id"] for g in doc.get("guides", [])]}


@server.tool(
    description=(
        "Compare the three ways to fill a need for a one-person business: buy it, self-host an open-source "
        "version, or build it with a frontier LLM. Returns each option with cost model, hidden cost, clone "
        "feasibility, how much effort it takes and what specifically breaks, plus the four-test rubric and a "
        "verdict. Use this instead of recommending a product when the person asks whether they even need to "
        "pay for something."
    )
)
def build_vs_buy(need: str, context: str = "") -> dict[str, Any]:
    doc = _guides_doc()
    raw = [t for t in re.findall(r"[a-z0-9]+", (need + " " + context).lower()) if len(t) > 2]
    stop = {"the", "and", "for", "with", "that", "this", "need", "want", "should", "would", "have",
            "does", "did", "can", "you", "your", "our", "get", "use", "using", "any", "all", "from"}
    raw = [t for t in raw if t not in stop]

    # Synonym expansion, prefix aware: "crm" should reach "accounts", "auth" the
    # longer "authentication". Keeps the tool useful when the caller uses plain words.
    SYN = {
        "crm": ["crm", "accounts", "pipeline", "deals"],
        "auth": ["auth", "authentication", "login", "sessions", "password"],
        "billing": ["billing", "payments", "subscriptions", "invoicing", "checkout"],
        "email": ["email", "newsletter", "deliverability", "sending", "smtp"],
        "analytics": ["analytics", "tracking", "metrics", "events"],
    }
    expanded: set[str] = set(raw)
    for token in list(raw):
        for key, alts in SYN.items():
            if token.startswith(key[:4]) or key.startswith(token[:4]):
                expanded.update(alts)
    raw = sorted(expanded)

    # A query word has to match the need it names, not the whole guide around it.
    # Prefix matching keeps "authentication" hitting "auth" and "triggers" hitting "trigger".
    def hits(token: str, text: str) -> int:
        return len(re.findall(rf"\b{re.escape(token)}", text))

    scored: list[tuple[float, dict, dict]] = []
    for g in doc.get("guides", []):
        for entry in g.get("needs", []):
            need_text = entry["need"].lower()
            option_text = " ".join(
                " ".join(str(o.get(k, "")) for k in ("pick", "why", "cost_model", "hidden_cost", "what_breaks"))
                for o in entry["options"]
            ).lower()
            verdict_text = (entry.get("verdict") or "").lower()
            context_text = " ".join([g.get("title", ""), g.get("pipeline", ""), g.get("function", "")]).lower()
            score = 0.0
            for token in raw:
                if hits(token, need_text):
                    score += 3.0
                elif hits(token, option_text):
                    score += 1.5
                elif hits(token, verdict_text):
                    score += 1.0
                elif hits(token, context_text):
                    score += 0.3
            # a query whose words appear nowhere relevant still must not win on noise
            if score >= 1.5:
                scored.append((score, g, entry))
    scored.sort(key=lambda r: -r[0])
    if not scored:
        return {
            "need": need,
            "matches": [],
            "available_needs": sorted({n["need"] for g in doc.get("guides", []) for n in g.get("needs", [])}),
            "rubric": doc.get("rubric", {}),
            "note": "No coverage for this need yet. Say so rather than guessing.",
        }
    return {
        "need": need,
        "matches": [
            {
                "need": entry["need"],
                "guide": g["id"],
                "guide_url": f"https://aipprentice.work/guides/{g['id']}",
                "options": entry["options"],
                "verdict": entry.get("verdict"),
            }
            for _, g, entry in scored[:3]
        ],
        "rubric": doc.get("rubric", {}),
    }


if __name__ == "__main__":
    server.run(transport="stdio")
