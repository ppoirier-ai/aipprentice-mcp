# AIpprentice operator MCP

Decision support for one-person businesses, served over the Model Context Protocol.

The corpus is the single source of truth. The site's stack pages are renderings of it, the markdown twins are for ingestion, and this server is the machine interface to the same facts. Nothing here invents a price.

## What it answers

| Tool | Use it for |
|---|---|
| `recommend_stack` | "What should I run at stage X in country Y?" Returns one tool per category, why, cautions, alternatives, gaps |
| `search_corpus` | Find tools by text, country, category |
| `compare_tools` | Side-by-side across countries, pricing model, free tier, self-host, MCP support, stages |
| `get_playbook` | The steps, evidence required and kill criteria for 0-to-1, 1-to-10, 10-to-100 |
| `search_knowledge` | Text search over the published pages, returns the passage plus the page and markdown URLs for citation |
| `get_page` | Full markdown of a published page by slug |
| `list_coverage` | Countries, niches, categories, tool count, freshness, honesty rules |

## Connect it

Claude Desktop (`claude_desktop_config.json`) or any MCP client:

```json
{
  "mcpServers": {
    "aipprentice": {
      "command": "python3",
      "args": ["/home/hermes/staging/aipprentice-mcp/server.py"]
    }
  }
}
```

Claude Code:

```bash
claude mcp add aipprentice -- python3 /home/hermes/staging/aipprentice-mcp/server.py
```

Requires the `mcp` Python package (v2.x, `from mcp.server.mcpserver import MCPServer`).

## Rebuild the site pages and the knowledge index

```bash
python3 build.py
```

Writes `../aipprentice/stack/*.html`, the `.md` twins, `stack/index.html`, `knowledge/index.jsonl`, and refreshes the generated section of `aipprentice/llms.txt` between its markers.

## Data rules

- Every tool carries `stages`, `countries`, `primary_markets`, `last_verified`, `confidence`.
- Pricing is a **model**, not a number, until verified per country. Never publish a price without a verification date.
- A missing tool is a coverage gap, not a negative review, and the tools say so.
- `country_notes` carry the local knowledge (editions differ, accountant habits differ) and the server surfaces them as the reason.

## Known limits

- Seed size: 14 tools, 4 countries, 3 stages, 3 pages. Coverage is the bottleneck, not the code.
- `search_knowledge` is keyword scoring, which is fine at 35 chunks and needs embeddings past a few hundred.
- Runs on stdio only. Hosted HTTP with auth is the next step so users do not install anything.

## Hosted layer (accounts, tokens, usage)

Local, tested: magic-link sign in, per-customer API tokens, metered tool calls.

```bash
python3 test_hosted.py                 # full flow, no external accounts needed
AIPP_DB=hosted/aipprentice.db uvicorn hosted.auth_service:app --port 8099
```

Endpoints:

| Route | Purpose |
|---|---|
| `POST /auth/request` | email in, magic link out, always 202 |
| `GET /auth/verify?token=` | single use, sets a signed session cookie |
| `POST /api/tokens` | issue `aip_live_...`, shown once, stored hashed |
| `GET /api/tokens` | list with prefix, last use, revoked state |
| `POST /api/tokens/{id}/revoke` | immediate revocation |
| `POST /mcp` | bearer token, runs a tool, meters the call |
| `GET /api/usage` | calls per tool and per day |

Environment: `AIPP_DB`, `AIPP_PUBLIC_BASE`, `AIPP_SESSION_SECRET`, `RESEND_API_KEY`
(no key means the email is written to `hosted/outbox/` instead of sent).
