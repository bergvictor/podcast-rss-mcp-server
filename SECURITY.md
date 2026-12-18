# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |

## Scope and Protections

This server only performs read-only HTTP GET requests to public podcast directory endpoints (Apple iTunes Search API and fyyd fallback) and caller-supplied public RSS feed URLs. It requires no API keys or credentials, performs no write operations, and does not bypass authentication, paywalls, CAPTCHAs, or bot protection.

- **SSRF protection:** Feed URLs must use `http` or `https` with no credentials or custom ports. Hostnames matching `localhost`, `.localhost`, `.local`, `.internal`, or `.localdomain`, single-label hosts, raw IP literals in private/loopback/link-local/reserved/multicast/unspecified/non-global ranges (including IPv4-mapped IPv6), and domains whose DNS resolution returns any non-public IP address are rejected. Redirect targets are validated hop-by-hop against the same guard (max 5 redirects).
- **XXE and DTD defense:** XML responses containing `<!DOCTYPE` or `<!ENTITY` declarations (case-insensitive) are rejected before invoking `xml.etree.ElementTree.fromstring`.
- **Response size and zip-bomb cap:** RSS responses are streamed with a strict 5 MB maximum decoded body size (2 MB for search JSON) and aborted immediately if `Content-Length` or streamed bytes exceed the limit.
- **Public metadata only:** Contact extraction returns strictly public metadata declared inside the RSS feed and performs no scraping of private or authenticated sources.

## Reporting a Vulnerability

If you discover a security vulnerability, please email victor.berg@vimplement.com with reproduction details instead of opening a public issue. Reports are acknowledged within 48 hours.
