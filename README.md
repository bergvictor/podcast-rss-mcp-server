# podcast-rss-mcp-server

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-io.github.bergvictor%2Fpodcast--rss--mcp--server-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=podcast-rss-mcp-server)
[![CI](https://github.com/bergvictor/podcast-rss-mcp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/bergvictor/podcast-rss-mcp-server/actions/workflows/ci.yml)

Standalone, MIT-licensed Model Context Protocol (MCP) server for searching public podcasts and parsing RSS 2.0 feeds over `stdio`. No API keys, OAuth tokens, or accounts are required.

All tools are strictly read-only and query public podcast directories (Apple iTunes Search API with automatic fyyd fallback) and caller-supplied public RSS feeds.

## Tools

| Tool | Parameters | Defaults | Purpose |
| --- | --- | --- | --- |
| `search_podcasts` | `query`, `limit`, `country` | required, `20`, `"US"` | Search public podcasts via iTunes Search API (falling back to `api.fyyd.de` on failure) with feed URLs, genres, and artwork |
| `get_podcast_feed` | `feed_url`, `max_episodes` | required, `20` | Parse RSS 2.0 channel metadata (`itunes`, `podcast`, `atom` namespaces) and recent episodes with parsed timestamps and durations |
| `extract_podcast_contacts` | `feed_url` | required | Extract strictly public RSS-declared owner/editor/webmaster fields, filtered deduplicated emails, and social links |
| `analyze_podcast_cadence` | `feed_url`, `sample_limit` | required, `50` | Measure episode intervals (average/median days), estimated frequency, average duration, 90-day activity, and owner email presence |

`limit` is clamped to `1..50` (invalid `country` defaults to `US`), `max_episodes` to `0..100`, and `sample_limit` to `5..200`. Requests use a 15-second timeout and perform a single polite retry on HTTP `429` honoring `Retry-After` (capped at 3 seconds).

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

- Live browser checker: [vimplement-tools.pages.dev/podcast-email-finder](https://vimplement-tools.pages.dev/podcast-email-finder/)
- Guide — Connecting Claude Code & Cursor to live public data APIs via MCP: [vimplement-tools.pages.dev/guides/claude-code-mcp-data-apis](https://vimplement-tools.pages.dev/guides/claude-code-mcp-data-apis/)
- Hosted Apify API (bulk discovery, scheduling, webhooks, datasets): [apify.com/vimplement/podcast-rss-host-email-episode-scraper](https://apify.com/vimplement/podcast-rss-host-email-episode-scraper)
- Done-for-you 48h async pipeline setup ($299 flat): [vimplement-tools.pages.dev/dfy-setup](https://vimplement-tools.pages.dev/dfy-setup/)
- Full 22-tool hosted MCP toolkit: [github.com/bergvictor/vimplement-mcp-toolkit](https://github.com/bergvictor/vimplement-mcp-toolkit)

## License

[MIT](LICENSE)
