# podcast-rss-mcp-server

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-io.github.bergvictor%2Fpodcast--rss--mcp--server-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=podcast-rss-mcp-server)
[![CI](https://github.com/bergvictor/podcast-rss-mcp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/bergvictor/podcast-rss-mcp-server/actions/workflows/ci.yml)

Standalone, MIT-licensed Model Context Protocol (MCP) server for searching public podcasts and parsing RSS 2.0 feeds over `stdio`. No API keys, OAuth tokens, or accounts are required.

All tools are strictly read-only and query public podcast directories (Apple iTunes Search API with automatic fyyd fallback) and caller-supplied public RSS feeds.

## Instant Hosted Cloud Access (Zero Local Setup)

Skip local `uvx`/Python setup — query live public datasets directly over hosted MCP, pay per call in Base USDC with no API key, or run bulk scheduled podcast email & RSS pipelines with Card/PayPal:

| Access Mode | Pricing & Billing | Direct Live Endpoints |
| --- | --- | --- |
| **Free Preview Remote MCP** | **`$0`** (zero auth, zero install) | [`vimplement-tools.pages.dev/api/mcp`](https://vimplement-tools.pages.dev/api/mcp) — `15` zero-auth tools + `x402_bulk_data_query` |
| **Pure Pay-Per-Call x402 MCP / REST** | **`$0.005–$0.01 / call`** (Base USDC, no API key) | [`vimplement-tools.pages.dev/api/x402/mcp`](https://vimplement-tools.pages.dev/api/x402/mcp) · [`vimplement-tools.pages.dev/x402/`](https://vimplement-tools.pages.dev/x402/) — **26/26 PaidByBots-verified** Base USDC endpoints (including verified `POST /api/x402/mcp`) |
| **Managed Bulk API on Apify Store** | **`$2 / 1k`** (`$1–$4/1k` suite, Card/PayPal live) | [Podcast Host Email, RSS Feed & Episode Scraper](https://apify.com/vimplement/podcast-rss-host-email-episode-scraper) (Gold `$1.20/1k`, `onlyWithEmail` + `onlyActiveDays` filters, cron schedules & CSV/JSON) |

## Tools

| Tool | Parameters | Defaults | Purpose |
| --- | --- | --- | --- |
| `search_podcasts` | `query`, `limit`, `country` | required, `20`, `"US"` | Search public podcasts via iTunes Search API (falling back to `api.fyyd.de` on failure) with feed URLs, genres, and artwork |
| `get_podcast_feed` | `feed_url`, `max_episodes` | required, `20` | Parse RSS 2.0 channel metadata (`itunes`, `podcast`, `atom` namespaces) and recent episodes with parsed timestamps and durations |
| `extract_podcast_contacts` | `feed_url` | required | Extract strictly public RSS-declared owner/editor/webmaster fields, filtered deduplicated emails, and social links |
| `analyze_podcast_cadence` | `feed_url`, `sample_limit` | required, `50` | Measure episode intervals (average/median days), estimated frequency, average duration, 90-day activity, and owner email presence |

`limit` is clamped to `1..50` (invalid `country` defaults to `US`), `max_episodes` to `0..100`, and `sample_limit` to `5..200`. Requests use a 15-second timeout and perform a single polite retry on HTTP `429` honoring `Retry-After` (capped at 3 seconds).

## Local `stdio` vs Hosted Remote MCP, x402, Apify & Automation Packages

Use this free MIT server for interactive podcast search and single-feed RSS inspection in Claude or Cursor. When you need bulk discovery across hundreds of shows, pre-billing `onlyWithEmail` + `onlyActiveDays` filters, unattended cron schedules, stateful `onlyNew` deduplication in n8n, bulk CSV/JSON exports, or Slack/Teams/CRM/n8n webhook alerts:

| Option | Pricing | What You Get |
| --- | --- | --- |
| **Local `stdio` MCP (this repo)** | `$0` (MIT, zero keys) | Interactive Apple Podcasts search (`<=50` results), RSS feed parsing, contact extraction & cadence analysis inside Claude Desktop or Cursor |
| **Zero-Auth Instant Remote MCP & x402 Catalog (Base USDC)** | `$0` MCP preview · `$0.005–$0.01/call` Base USDC (`eip155:8453`, zero API key) | **15 live hosted tools** (Healthy on Glama & Official MCP Registry `v1.24.0`) at [vimplement-tools.pages.dev/api/mcp](https://vimplement-tools.pages.dev/api/mcp) ([Quickstart](https://vimplement-tools.pages.dev/mcp-server/)) covering SEC EDGAR, Federal Register, OpenFDA, CISA KEV, OFAC, SAM.gov, EU TED, ATS Jobs, Markets, Shopify & Brreg · **15 x402 endpoints** (OpenAPI 3.0.3): [x402 Docs](https://vimplement-tools.pages.dev/x402/) · [OpenAPI 3.0.3](https://vimplement-tools.pages.dev/api/x402/openapi.json) · [`/.well-known/x402`](https://vimplement-tools.pages.dev/.well-known/x402) |
| **Hosted Apify PPE Actor** | `$2 / 1,000` podcasts (Gold `$1.20/1k` · `$0.00005` start · `$5/mo` free credit, `$0` idle) | [Podcast Host Email, RSS Feed & Episode Scraper](https://apify.com/vimplement/podcast-rss-host-email-episode-scraper) — `onlyWithEmail` + `onlyActiveDays` pre-billing filters (`$0` filtered), sponsor signals, `<podcast:transcript>`, cron schedules & bulk CSV/JSON |
| **Live Browser Checker, Guide & n8n** | `$0` (no signup / MIT JSON) | [Live Podcast Email & RSS Finder](https://vimplement-tools.pages.dev/podcast-email-finder/) · [Guide: Claude Code & Cursor MCP Data APIs](https://vimplement-tools.pages.dev/guides/claude-code-mcp-data-apis/) · [n8n Workflow #05](https://vimplement-tools.pages.dev/n8n-templates/) |
| **Done-For-You 48-Hour Automation Packages** | `$499–$1,499` fixed (`$299` single-pipeline starter, `$0` retainer) | [Done-For-You 48-Hour n8n / Slack / CRM Automation Packages](https://vimplement-tools.pages.dev/automation-packages/) · [Podcast quick setup (`$299`) into HubSpot, Clay, Slack, Teams, Sheets, or n8n](https://vimplement-tools.pages.dev/dfy-setup/?preset=podcast) |

### Zero-Auth Instant Remote MCP (`15` Live Tools) & x402 Base USDC Pay-Per-Call

Alongside the hosted Podcast RSS Apify Actor above, you can connect directly to our hosted **15-tool Streamable HTTP Remote MCP** (Healthy on Glama & Official MCP Registry `v1.24.0`, zero API key required — see [MCP Server Quickstart](https://vimplement-tools.pages.dev/mcp-server/)):

```bash
claude mcp add --transport http vimplement-live https://vimplement-tools.pages.dev/api/mcp
```

Cursor / Claude Desktop `mcp.json`: `{"mcpServers": {"vimplement-live": {"url": "https://vimplement-tools.pages.dev/api/mcp"}}}`

Browse all **15 pay-per-call Base Mainnet USDC** (`eip155:8453`, `$0.005–$0.01/call`, zero API keys) companion endpoints at [vimplement-tools.pages.dev/x402/](https://vimplement-tools.pages.dev/x402/), [OpenAPI 3.0.3 Spec](https://vimplement-tools.pages.dev/api/x402/openapi.json), and [`/.well-known/x402`](https://vimplement-tools.pages.dev/.well-known/x402).

## Installation

Run directly with `uvx`:

```bash
uvx --from git+https://github.com/bergvictor/podcast-rss-mcp-server podcast-rss-mcp
```

Or install with `pip` inside a virtual environment (Python 3.10+):

```bash
python -m venv .venv
.venv/bin/pip install git+https://github.com/bergvictor/podcast-rss-mcp-server.git
```

Or run with Docker:

```bash
docker run -i --rm ghcr.io/bergvictor/podcast-rss-mcp-server:0.1.0
```

## Client Configuration

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "podcast-rss": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/bergvictor/podcast-rss-mcp-server", "podcast-rss-mcp"]
    }
  }
}
```

### Cursor

Add to `.cursor/mcp.json` (project) or `~/.cursor/mcp.json` (global):

```json
{
  "mcpServers": {
    "podcast-rss": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/bergvictor/podcast-rss-mcp-server", "podcast-rss-mcp"]
    }
  }
}
```

### Docker (Claude Desktop / Cursor)

```json
{
  "mcpServers": {
    "podcast-rss": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "ghcr.io/bergvictor/podcast-rss-mcp-server:0.1.0"]
    }
  }
}
```

## Security and Read-Only Scope

- **Read-only only:** No authentication, write operations, or bypassing of paywalls, CAPTCHAs, or bot walls. Contact extraction returns strictly public RSS-declared metadata.
- **SSRF protection:** Rejects non-`http(s)` schemes, credentials, custom ports, `localhost`, `.local`/`.internal`/`.localdomain` hostnames, single-label hosts, raw non-public IP literals (private, loopback, link-local, reserved, multicast, unspecified, including IPv4-mapped IPv6), and domains resolving to non-public IPs. Redirect targets are validated hop-by-hop against the same guard.
- **XXE and DTD defense:** Rejects XML payloads containing `<!DOCTYPE` or `<!ENTITY` declarations (case-insensitive) before parsing with `xml.etree.ElementTree`.
- **Body size cap:** Streams RSS responses with a strict 5 MB maximum decoded size (2 MB for search JSON) to defend against oversized feeds and zip bombs.

See [SECURITY.md](SECURITY.md) for vulnerability reporting.

## Development

```bash
git clone https://github.com/bergvictor/podcast-rss-mcp-server.git
cd podcast-rss-mcp-server
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
```

## Related Tools & Guides

- B2B Lead Enrichment & RAG API suite overview: [vimplement-tools.pages.dev/b2b-lead-enrichment-rag-api](https://vimplement-tools.pages.dev/b2b-lead-enrichment-rag-api/)
- Done-For-You 48-Hour n8n / Slack / CRM Automation Packages (`$499–$1,499`): [vimplement-tools.pages.dev/automation-packages](https://vimplement-tools.pages.dev/automation-packages/)
- Zero-Auth 15-tool Remote MCP Quickstart & 22-tool hosted MCP toolkit (`v1.24.0` on Official MCP Registry & Glama): [vimplement-tools.pages.dev/mcp-server](https://vimplement-tools.pages.dev/mcp-server/) · [github.com/bergvictor/vimplement-mcp-toolkit](https://github.com/bergvictor/vimplement-mcp-toolkit)

## License

[MIT](LICENSE)
