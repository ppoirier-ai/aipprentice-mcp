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
        slugs = sorted({c["slug"] for c in _chunks()})
        return {"error": f"unknown slug '{slug}'", "available": slugs}
    return {
        "slug": slug,
        "markdown": path.read_text(encoding="utf-8"),
        "url": f"https://aipprentice.work/stack/{slug}",
    }


if __name__ == "__main__":
    server.run(transport="stdio")
