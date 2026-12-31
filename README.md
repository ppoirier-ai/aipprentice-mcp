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
- Keyword search now does light stemming, so "invoicing" finds "invoice". Not semantic.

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
| `POST /mcp` | MCP protocol endpoint (streamable HTTP, stateless), bearer token |
| `POST /rpc` | plain JSON `{tool, arguments}`, a debugging shortcut |
| `GET /api/usage` | calls per tool and per day |

Environment: `AIPP_DB`, `AIPP_PUBLIC_BASE`, `AIPP_SESSION_SECRET`, `RESEND_API_KEY`
(no key means the email is written to `hosted/outbox/` instead of sent).

## Deploy on Vercel

`api/index.py` exports the ASGI app and `vercel.json` sends every path to it.
Info comes from `requirements.txt`, Python 3.12 from `.python-version`.

1. Import this repository as a new Vercel project. Framework preset: **Other**.
2. Set the environment variables in Project Settings, Production and Preview:
   - `AIPP_STATIC_TOKEN` a long random string, the token customers paste now
   - `AIPP_SESSION_SECRET` another long random string
   - `AIPP_PUBLIC_BASE` `https://mcp.aipprentice.work`
   - `DATABASE_URL` only when a reachable Postgres exists (see below)
3. Add the domain `mcp.aipprentice.work` to the project.
4. Deploy, then check `/health` and run the client test below.

```bash
claude mcp add --transport http aipprentice https://mcp.aipprentice.work/mcp \
  --header "Authorization: Bearer $AIPP_STATIC_TOKEN"
```

### The one thing that will bite: database reachability

Vercel functions have IPv4-only egress (measured: `44.223.103.113`). A fresh
Supabase project's direct host `db.<ref>.supabase.co` resolves to IPv6 only, so a
Vercel function cannot open a Postgres socket to it, with any driver. The
Supabase pooler on that host also answers only over IPv6, and the shared
`aws-N-<region>.pooler.supabase.com` hosts returned `tenant/user not found` for
this project across 30 region combinations.

That is why the app runs without a database at all: with `AIPP_STATIC_TOKEN` set,
`/mcp` serves every tool and `/health` reports `"database": "unreachable"`. Token
accounts, per-customer metering and magic links light up as soon as a reachable
Postgres is attached. Three ways to get one:

- Supabase IPv4 add-on, about $4/month, keeps everything else as is
- Neon free tier, IPv4, only `DATABASE_URL` changes
- Host the service somewhere with IPv6 egress instead of Vercel

Supabase projects used through `supabase-js` over HTTPS never hit this, because
the Data API is plain HTTPS on 443. Only a direct Postgres socket does.
