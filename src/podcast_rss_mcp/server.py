from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import ipaddress
import json
import math
import re
import socket
import statistics
from typing import Any
from urllib.parse import urljoin, urlparse, urlunparse
import xml.etree.ElementTree as ET

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from podcast_rss_mcp import __version__

USER_AGENT = f"podcast-rss-mcp-server/{__version__} victor.berg@vimplement.com"
REQUEST_TIMEOUT = 15.0
MAX_RETRY_AFTER = 3.0
MAX_REDIRECTS = 5
MAX_FEED_BYTES = 5 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_SEARCH_LIMIT = 50
MAX_EPISODES = 100
MIN_SAMPLE_LIMIT = 5
MAX_SAMPLE_LIMIT = 200
MAX_DESCRIPTION_CHARS = 2000
MAX_SUMMARY_CHARS = 1000

ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
FYYD_SEARCH_URL = "https://api.fyyd.de/0.2/search/podcast"

_NS_ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
_NS_PODCAST = "https://podcastindex.org/namespace/1.0"
_NS_ATOM = "http://www.w3.org/2005/Atom"
_NS_CONTENT = "http://purl.org/rss/1.0/modules/content/"

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain")
_HOST_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)
_COUNTRY_RE = re.compile(r"^[A-Za-z]{2}$")
_XML_ENCODING_RE = re.compile(rb'encoding=["\']([A-Za-z0-9._-]+)["\']', re.IGNORECASE)
_DTD_ENTITY_BYTES_RE = re.compile(rb"<!\s*(?:doctype|entity)\b", re.IGNORECASE)
_DTD_ENTITY_STR_RE = re.compile(r"<!\s*(?:doctype|entity)\b", re.IGNORECASE)
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_BLOCK_TAG_RE = re.compile(
    r"</?(?:p|div|br|li|ul|ol|h[1-6]|blockquote|tr|td|th|hr|section|article|header|footer)\b[^>]*>",
    re.IGNORECASE,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,24}")
_URL_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
_ASSET_EXT_RE = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|mp3|m4a|wav)$", re.IGNORECASE)

_IGNORED_EMAIL_LOCALS = frozenset({
    "noreply",
    "no-reply",
    "no_reply",
    "donotreply",
    "do-not-reply",
    "do_not_reply",
    "postmaster",
    "mailer-daemon",
    "bounce",
    "bounces",
    "notifications",
    "automated",
})
_IGNORED_EMAIL_DOMAINS = frozenset({
    "example.com",
    "example.org",
    "example.net",
    "localhost",
    "invalid",
    "apple.com",
    "w3.org",
    "anchor.fm",
    "spotify.com",
    "buzzsprout.com",
    "libsyn.com",
    "megaphone.fm",
    "simplecast.com",
    "transistor.fm",
    "podbean.com",
    "captivate.fm",
    "acast.com",
    "spreaker.com",
    "rss.com",
    "soundcloud.com",
    "substack.com",
    "art19.com",
    "omnycontent.com",
    "omny.fm",
    "redcircle.com",
    "blubrry.com",
    "podomatic.com",
    "riverside.fm",
    "fireside.fm",
    "castos.com",
    "audioboom.com",
    "podigee.io",
    "podigee.com",
    "ausha.co",
    "zencastr.com",
    "feedburner.com",
})
_SOCIAL_DOMAINS = (
    "x.com",
    "twitter.com",
    "youtube.com",
    "instagram.com",
    "linkedin.com",
    "tiktok.com",
    "github.com",
    "substack.com",
)
_CONTACTS_NOTE = "Strictly public contact metadata declared in the podcast RSS feed."

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)

mcp = MCPServer("podcast-rss-mcp-server", version=__version__)


class _FetchError(Exception):
    pass


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _num(val: Any) -> float | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _is_non_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _is_non_public_ip(ip.ipv4_mapped)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or not ip.is_global
    )


def _assert_public_host(host: str) -> None:
    if not host or host == "localhost" or host.endswith(_BLOCKED_SUFFIXES):
        raise ValueError(f"Blocked non-public host: {host}.")

    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_non_public_ip(literal_ip):
            raise ValueError(f"Blocked non-public IP address: {host}.")
        return

    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError(f"Invalid host: {host}.") from exc

    if not _HOST_RE.match(ascii_host):
        raise ValueError(f"Invalid host: {host}.")

    try:
        infos = socket.getaddrinfo(ascii_host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve host: {host}.") from exc

    if not infos:
        raise ValueError(f"Could not resolve host: {host}.")

    for info in infos:
        resolved_ip = ipaddress.ip_address(info[4][0])
        if _is_non_public_ip(resolved_ip):
            raise ValueError(f"Blocked host resolving to non-public IP: {host}.")


def _normalize_http_url(raw: str) -> tuple[str, str]:
    text = raw.strip()
    if not text or any(ch.isspace() for ch in text):
        raise ValueError("Enter a valid http(s) RSS feed URL.")

    parsed = urlparse(text)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError("Only http and https URLs are supported.")

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Enter a valid http(s) RSS feed URL.") from exc

    default_port = 443 if scheme == "https" else 80
    if parsed.username or parsed.password or (port is not None and port != default_port):
        raise ValueError("URLs must not include credentials or a custom port.")

    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        raise ValueError("Enter a valid http(s) RSS feed URL.")

    netloc = f"[{host}]" if ":" in host else host
    normalized = urlunparse((scheme, netloc, parsed.path or "/", parsed.params, parsed.query, ""))
    return normalized, host


async def _prepare_url(raw: str) -> tuple[str, str]:
    url, host = _normalize_http_url(raw)
    await asyncio.to_thread(_assert_public_host, host)
    return url, host


def _client(timeout: float = REQUEST_TIMEOUT) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
        follow_redirects=False,
    )


async def _stream_once_with_retry(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any] | None,
    headers: dict[str, str],
    host: str,
    max_bytes: int,
) -> tuple[int, httpx.Headers, str | None, str, bytes]:
    for attempt in range(2):
        retry_delay: float | None = None
        try:
            async with client.stream("GET", url, params=params, headers=headers) as resp:
                status = resp.status_code
                resp_headers = resp.headers
                encoding = resp.encoding
                request_url = str(resp.request.url)

                if status == 429 and attempt == 0:
                    retry_after = _num(resp_headers.get("retry-after"))
                    retry_delay = min(MAX_RETRY_AFTER, retry_after) if retry_after and retry_after > 0 else 0.5
                elif status in _REDIRECT_STATUSES or status >= 400:
                    return status, resp_headers, encoding, request_url, b""
                else:
                    content_length = _num(resp_headers.get("content-length"))
                    if content_length is not None and content_length > max_bytes:
                        raise _FetchError(f"Response from {host} exceeds the {max_bytes // (1024 * 1024)} MB limit.")

                    buf = bytearray()
                    async for chunk in resp.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise _FetchError(f"Response from {host} exceeds the {max_bytes // (1024 * 1024)} MB limit.")
                    return status, resp_headers, encoding, request_url, bytes(buf)
        except httpx.TimeoutException as exc:
            raise _FetchError(f"Request to {host} timed out after {int(REQUEST_TIMEOUT)}s.") from exc
        except httpx.RequestError as exc:
            raise _FetchError(f"Network error contacting {host} ({type(exc).__name__}).") from exc

        if retry_delay is not None:
            await asyncio.sleep(retry_delay)

    raise _FetchError(f"{host} rate-limited the request (HTTP 429). Try again shortly.")


async def _fetch_bytes(
    client: httpx.AsyncClient,
    url: str,
    host: str,
    *,
    params: dict[str, Any] | None = None,
    accept: str,
    max_bytes: int,
) -> tuple[bytes, str | None, str]:
    current_url = url
    current_host = host
    query_params = params
    verified_hosts = {host}
    headers = {"Accept": accept}

    for _ in range(MAX_REDIRECTS + 1):
        status, resp_headers, encoding, request_url, body = await _stream_once_with_retry(
            client, current_url, query_params, headers, current_host, max_bytes
        )
        if status in _REDIRECT_STATUSES and "location" in resp_headers:
            resolved_next = urljoin(request_url, resp_headers["location"])
            try:
                next_url, next_host = _normalize_http_url(resolved_next)
                if next_host not in verified_hosts:
                    await asyncio.to_thread(_assert_public_host, next_host)
                    verified_hosts.add(next_host)
            except ValueError as exc:
                raise _FetchError(str(exc)) from exc
            current_url = next_url
            current_host = next_host
            query_params = None
            continue

        if status in (401, 403):
            raise _FetchError(f"Access denied by {current_host} (HTTP {status}).")
        if status == 404:
            raise _FetchError(f"Resource not found on {current_host} (HTTP 404).")
        if status == 429:
            retry_after = _num(resp_headers.get("retry-after"))
            hint = f" (retry after {int(math.ceil(retry_after))}s)" if retry_after and retry_after > 0 else ""
            raise _FetchError(f"{current_host} rate-limited the request (HTTP 429){hint}. Try again shortly.")
        if status >= 400:
            raise _FetchError(f"{current_host} returned HTTP {status}.")

        return body, encoding, current_url

    raise _FetchError(f"Too many redirects while contacting {host}.")


def _decode_xml(raw: bytes, header_encoding: str | None) -> str:
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return raw.decode("utf-32")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")

    candidates: list[str] = []
    match = _XML_ENCODING_RE.search(raw[:256])
    if match:
        candidates.append(match.group(1).decode("ascii", errors="ignore"))
    if header_encoding:
        candidates.append(header_encoding)
    candidates.extend(("utf-8", "latin-1"))

    for enc in candidates:
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_rss_channel(raw: bytes, header_encoding: str | None) -> ET.Element:
    if _DTD_ENTITY_BYTES_RE.search(raw):
        raise _FetchError("Rejected XML feed containing DOCTYPE or ENTITY declarations.")

    text = _decode_xml(raw, header_encoding)
    if _DTD_ENTITY_STR_RE.search(text):
        raise _FetchError("Rejected XML feed containing DOCTYPE or ENTITY declarations.")

    cleaned = text.lstrip("\ufeff \t\r\n")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise _FetchError(f"URL did not return valid RSS XML ({exc}).") from exc

    channel = root.find("channel")
    if channel is None:
        local = root.tag.rsplit("}", 1)[-1].lower()
        if local == "channel":
            channel = root
        else:
            raise _FetchError("URL did not return a valid RSS 2.0 podcast feed (missing <channel>).")
    return channel


def _strip_html(raw: Any, max_chars: int = MAX_DESCRIPTION_CHARS) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    unescaped = html.unescape(raw)
    without_scripts = _SCRIPT_STYLE_RE.sub(" ", unescaped)
    without_blocks = _BLOCK_TAG_RE.sub(" ", without_scripts)
    plain = html.unescape(_TAG_RE.sub("", without_blocks))
    cleaned = _WS_RE.sub(" ", plain).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_chars:
        return cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


def _text(elem: ET.Element | None) -> str | None:
    if elem is None:
        return None
    val = "".join(elem.itertext()).strip()
    return val or None


def _first_text(parent: ET.Element, *tags: str) -> str | None:
    for tag in tags:
        val = _text(parent.find(tag))
        if val is not None:
            return val
    return None


def _parse_explicit(raw: str | None) -> bool | None:
    if raw is None:
        return None
    low = raw.strip().lower()
    if low in ("true", "yes", "explicit"):
        return True
    if low in ("false", "no", "clean"):
        return False
    return None


def _parse_duration(raw: str | None) -> int | None:
    if not raw:
        return None
    text = raw.strip()
    if ":" in text:
        parts = [p.strip() for p in text.split(":")]
        if len(parts) not in (2, 3) or any(not p.isdigit() for p in parts[:-1]):
            return None
        secs = _num(parts[-1])
        if secs is None or secs < 0:
            return None
        if len(parts) == 2:
            return int(round(int(parts[0]) * 60 + secs))
        return int(round(int(parts[0]) * 3600 + int(parts[1]) * 60 + secs))

    val = _num(text)
    if val is None or val < 0:
        return None
    return int(round(val))


def _parse_pubdate(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = raw.strip()
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        dt = None
    if dt is None:
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _to_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _extract_website_url(channel: ET.Element) -> str | None:
    link = _text(channel.find("link"))
    if link:
        return link
    fallback: str | None = None
    for atom_link in channel.findall(f"{{{_NS_ATOM}}}link"):
        href = (atom_link.attrib.get("href") or "").strip()
        if not href:
            continue
        rel = (atom_link.attrib.get("rel") or "alternate").strip().lower()
        if rel == "alternate":
            return href
        if rel != "self" and fallback is None:
            fallback = href
    return fallback


def _extract_categories(channel: ET.Element) -> list[str]:
    seen: list[str] = []
    seen_lower: set[str] = set()

    def add(value: str | None) -> None:
        if not value:
            return
        cleaned = value.strip()
        key = cleaned.lower()
        if cleaned and key not in seen_lower:
            seen_lower.add(key)
            seen.append(cleaned)

    for cat in channel.iter(f"{{{_NS_ITUNES}}}category"):
        add(cat.attrib.get("text"))
    if not seen:
        for cat in channel.findall("category"):
            add(_text(cat))
    return seen


def _extract_channel_meta(channel: ET.Element) -> dict[str, Any]:
    owner = channel.find(f"{{{_NS_ITUNES}}}owner")
    owner_name = _first_text(owner, f"{{{_NS_ITUNES}}}name", "name") if owner is not None else None
    owner_email = _first_text(owner, f"{{{_NS_ITUNES}}}email", "email") if owner is not None else None

    image_url: str | None = None
    itunes_img = channel.find(f"{{{_NS_ITUNES}}}image")
    if itunes_img is not None:
        image_url = (itunes_img.attrib.get("href") or "").strip() or None
    if image_url is None:
        image_el = channel.find("image")
        image_url = _text(image_el.find("url")) if image_el is not None else None

    raw_desc = _first_text(channel, "description", f"{{{_NS_ITUNES}}}summary", f"{{{_NS_CONTENT}}}encoded")
    return {
        "title": _text(channel.find("title")) or "",
        "description": _strip_html(raw_desc, MAX_DESCRIPTION_CHARS),
        "website_url": _extract_website_url(channel),
        "language": _text(channel.find("language")),
        "author": _first_text(channel, f"{{{_NS_ITUNES}}}author", "author", "managingEditor"),
        "owner_name": owner_name,
        "owner_email": owner_email,
        "managing_editor": _text(channel.find("managingEditor")),
        "webmaster": _text(channel.find("webMaster")),
        "categories": _extract_categories(channel),
        "explicit": _parse_explicit(_text(channel.find(f"{{{_NS_ITUNES}}}explicit"))),
        "image_url": image_url,
    }


def _parse_episode(item: ET.Element) -> dict[str, Any]:
    pub_raw = _text(item.find("pubDate"))
    pub_dt = _parse_pubdate(pub_raw)
    dur_raw = _text(item.find(f"{{{_NS_ITUNES}}}duration"))
    enclosure = item.find("enclosure")
    link = _text(item.find("link"))
    if link is None:
        atom_link = item.find(f"{{{_NS_ATOM}}}link")
        if atom_link is not None:
            link = (atom_link.attrib.get("href") or "").strip() or None
    raw_summary = _first_text(item, f"{{{_NS_ITUNES}}}summary", "description", f"{{{_NS_CONTENT}}}encoded")
    return {
        "title": _text(item.find("title")) or "",
        "published_at": pub_raw,
        "published_iso": _to_iso(pub_dt),
        "duration_raw": dur_raw,
        "duration_seconds": _parse_duration(dur_raw),
        "guid": _text(item.find("guid")),
        "link": link,
        "audio_url": (enclosure.attrib.get("url") or "").strip() or None if enclosure is not None else None,
        "audio_type": (enclosure.attrib.get("type") or "").strip() or None if enclosure is not None else None,
        "summary": _strip_html(raw_summary, MAX_SUMMARY_CHARS),
    }


def _is_ignored_email(email: str) -> bool:
    local, _, domain = email.partition("@")
    if not local or not domain or local in _IGNORED_EMAIL_LOCALS:
        return True
    if _ASSET_EXT_RE.search(domain):
        return True
    return any(domain == d or domain.endswith(f".{d}") for d in _IGNORED_EMAIL_DOMAINS)


def _extract_emails(texts: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for blob in texts:
        for raw in _EMAIL_RE.findall(blob):
            email = raw.lower().rstrip(".")
            if email in seen or _is_ignored_email(email):
                continue
            seen.add(email)
            found.append(email)
    return found


def _clean_social_url(raw: str) -> str | None:
    cleaned = raw.strip().rstrip(".,;:!?]}>\"'")
    while cleaned.endswith(")") and cleaned.count(")") > cleaned.count("("):
        cleaned = cleaned[:-1]
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    matched = next((d for d in _SOCIAL_DOMAINS if host == d or host.endswith(f".{d}")), None)
    if matched is None:
        return None
    has_profile_subdomain = matched == "substack.com" and host not in ("substack.com", "www.substack.com")
    if not has_profile_subdomain and not parsed.path.strip("/"):
        return None
    return cleaned


def _extract_social_links(channel: ET.Element, text_blobs: list[str]) -> list[str]:
    candidates: list[str] = []
    link = _text(channel.find("link"))
    if link:
        candidates.append(link)
    for el in channel.findall(f"{{{_NS_ATOM}}}link"):
        href = el.attrib.get("href")
        if href:
            candidates.append(href)
    for el in channel.findall(f"{{{_NS_PODCAST}}}socialInteract"):
        for attr in ("uri", "accountUrl"):
            val = el.attrib.get(attr)
            if val:
                candidates.append(val)
    for el in channel.findall(f"{{{_NS_PODCAST}}}funding"):
        val = el.attrib.get("url")
        if val:
            candidates.append(val)
    for el in channel.findall(f"{{{_NS_PODCAST}}}person"):
        val = el.attrib.get("href")
        if val:
            candidates.append(val)
    for blob in text_blobs:
        candidates.extend(_URL_RE.findall(blob))

    links: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        cleaned = _clean_social_url(raw)
        if not cleaned:
            continue
        key = cleaned.rstrip("/").lower()
        if key not in seen:
            seen.add(key)
            links.append(cleaned)
    return links


def _estimate_frequency(gaps: list[float]) -> str:
    if len(gaps) < 2:
        return "insufficient_data"
    avg = sum(gaps) / len(gaps)
    median = statistics.median(gaps)
    if len(gaps) >= 3 and avg > 0 and (statistics.pstdev(gaps) / avg) > 1.0 and (max(gaps) - min(gaps)) > 21.0:
        return "irregular"
    if median <= 1.5:
        return "daily"
    if median <= 4.5:
        return "multiple_weekly"
    if median <= 9.5:
        return "weekly"
    if median <= 18.0:
        return "biweekly"
    if median <= 45.0:
        return "monthly"
    return "quarterly_or_slower"


async def _load_feed(feed_url: str) -> tuple[str, str, ET.Element]:
    normalized_url, host = await _prepare_url(feed_url)
    async with _client() as client:
        raw, encoding, final_url = await _fetch_bytes(
            client,
            normalized_url,
            host,
            accept="application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
            max_bytes=MAX_FEED_BYTES,
        )
    channel = _parse_rss_channel(raw, encoding)
    return normalized_url, final_url, channel


def _normalize_itunes_podcast(raw: dict[str, Any]) -> dict[str, Any]:
    genres_raw = raw.get("genres")
    genres = [str(g).strip() for g in genres_raw if str(g).strip()] if isinstance(genres_raw, list) else []
    track_count = raw.get("trackCount")
    return {
        "id": raw.get("collectionId") or raw.get("trackId"),
        "title": raw.get("collectionName") or raw.get("trackName") or "",
        "artist": raw.get("artistName") or "",
        "feed_url": raw.get("feedUrl") or None,
        "primary_genre": raw.get("primaryGenreName") or None,
        "genres": genres,
        "track_count": track_count if isinstance(track_count, int) and not isinstance(track_count, bool) else None,
        "release_date": raw.get("releaseDate") or None,
        "country": raw.get("country") or None,
        "artwork_url": raw.get("artworkUrl600") or raw.get("artworkUrl100") or raw.get("artworkUrl60") or None,
        "store_url": raw.get("collectionViewUrl") or raw.get("trackViewUrl") or None,
    }


def _normalize_fyyd_podcast(raw: dict[str, Any]) -> dict[str, Any]:
    cats_raw = raw.get("categories")
    genres = [str(c) for c in cats_raw] if isinstance(cats_raw, list) else []
    ep_count = raw.get("episode_count")
    return {
        "id": raw.get("id"),
        "title": raw.get("title") or "",
        "artist": raw.get("author") or "",
        "feed_url": raw.get("xmlURL") or None,
        "primary_genre": genres[0] if genres else None,
        "genres": genres,
        "track_count": ep_count if isinstance(ep_count, int) and not isinstance(ep_count, bool) else None,
        "release_date": raw.get("lastpub") or None,
        "country": None,
        "artwork_url": raw.get("imgURL") or raw.get("smallImageURL") or raw.get("thumbImageURL") or None,
        "store_url": raw.get("url_fyyd") or raw.get("htmlURL") or None,
    }


async def _fetch_search_json(client: httpx.AsyncClient, url: str, params: dict[str, Any]) -> Any:
    prepared_url, host = await _prepare_url(url)
    raw, _, _ = await _fetch_bytes(
        client,
        prepared_url,
        host,
        params=params,
        accept="application/json",
        max_bytes=MAX_JSON_BYTES,
    )
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _FetchError(f"{host} returned invalid JSON.") from exc


@mcp.tool(annotations=READ_ONLY)
async def search_podcasts(query: str, limit: int = 20, country: str = "US") -> str:
    """Search public podcasts via the iTunes Search API with automatic fallback to fyyd."""
    term = query.strip()
    if not term:
        return _json({"error": "Enter a non-empty search query."})

    cap = _clamp(limit, 1, MAX_SEARCH_LIMIT)
    country_clean = country.strip().upper() if _COUNTRY_RE.match(country.strip()) else "US"
    warnings: list[str] = []

    async with _client() as client:
        try:
            payload = await _fetch_search_json(
                client,
                ITUNES_SEARCH_URL,
                {"media": "podcast", "entity": "podcast", "term": term, "limit": cap, "country": country_clean},
            )
            results = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(results, list):
                raise _FetchError("itunes.apple.com returned an unexpected search payload.")
            podcasts = [_normalize_itunes_podcast(r) for r in results if isinstance(r, dict)][:cap]
            return _json({
                "query": term,
                "country": country_clean,
                "source": "itunes",
                "count": len(podcasts),
                "podcasts": podcasts,
                "warnings": warnings,
            })
        except (ValueError, _FetchError) as exc:
            itunes_err = str(exc)
            warnings.append(f"iTunes search failed ({itunes_err}); fell back to fyyd.")

        fyyd_err: str | None = None
        saw_fyyd_ok = False
        for param_name in ("title", "term"):
            try:
                payload = await _fetch_search_json(
                    client,
                    FYYD_SEARCH_URL,
                    {param_name: term, "count": cap},
                )
            except (ValueError, _FetchError) as exc:
                fyyd_err = str(exc)
                continue
            data = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(data, list):
                fyyd_err = "api.fyyd.de returned an unexpected search payload."
                continue
            saw_fyyd_ok = True
            podcasts = [_normalize_fyyd_podcast(r) for r in data if isinstance(r, dict)][:cap]
            if podcasts:
                return _json({
                    "query": term,
                    "country": country_clean,
                    "source": "fyyd",
                    "count": len(podcasts),
                    "podcasts": podcasts,
                    "warnings": warnings,
                })

        if saw_fyyd_ok:
            return _json({
                "query": term,
                "country": country_clean,
                "source": "fyyd",
                "count": 0,
                "podcasts": [],
                "warnings": warnings,
            })

    return _json({"error": f"Podcast search failed. iTunes: {itunes_err} fyyd: {fyyd_err or 'unavailable'}"})


@mcp.tool(annotations=READ_ONLY)
async def get_podcast_feed(feed_url: str, max_episodes: int = 20) -> str:
    """Fetch and parse a public podcast RSS 2.0 feed, returning channel metadata and recent episodes."""
    try:
        normalized_url, final_url, channel = await _load_feed(feed_url)
    except (ValueError, _FetchError) as exc:
        return _json({"error": str(exc)})

    cap = _clamp(max_episodes, 0, MAX_EPISODES)
    meta = _extract_channel_meta(channel)
    items = channel.findall("item")
    episodes = [_parse_episode(item) for item in items[:cap]]

    return _json({
        "feed_url": normalized_url,
        "final_url": final_url,
        "title": meta["title"],
        "description": meta["description"],
        "website_url": meta["website_url"],
        "language": meta["language"],
        "author": meta["author"],
        "owner_name": meta["owner_name"],
        "owner_email": meta["owner_email"],
        "categories": meta["categories"],
        "explicit": meta["explicit"],
        "image_url": meta["image_url"],
        "total_episodes_in_feed": len(items),
        "episodes": episodes,
    })


@mcp.tool(annotations=READ_ONLY)
async def extract_podcast_contacts(feed_url: str) -> str:
    """Extract strictly public contact metadata, filtered emails, and social links from a podcast RSS feed."""
    try:
        normalized_url, _, channel = await _load_feed(feed_url)
    except (ValueError, _FetchError) as exc:
        return _json({"error": str(exc)})

    meta = _extract_channel_meta(channel)
    text_blobs: list[str] = []
    for val in (meta["owner_email"], meta["managing_editor"], meta["webmaster"]):
        if val:
            text_blobs.append(val)
    for tag in ("description", f"{{{_NS_ITUNES}}}summary", f"{{{_NS_ITUNES}}}subtitle", f"{{{_NS_CONTENT}}}encoded"):
        raw = _text(channel.find(tag))
        if raw:
            text_blobs.append(html.unescape(raw))
    for person in channel.findall(f"{{{_NS_PODCAST}}}person"):
        for val in (_text(person), person.attrib.get("href")):
            if val:
                text_blobs.append(val)

    return _json({
        "feed_url": normalized_url,
        "title": meta["title"],
        "website_url": meta["website_url"],
        "owner_name": meta["owner_name"],
        "owner_email": meta["owner_email"],
        "managing_editor": meta["managing_editor"],
        "webmaster": meta["webmaster"],
        "emails_found": _extract_emails(text_blobs),
        "social_links": _extract_social_links(channel, text_blobs),
        "note": _CONTACTS_NOTE,
    })


@mcp.tool(annotations=READ_ONLY)
async def analyze_podcast_cadence(feed_url: str, sample_limit: int = 50) -> str:
    """Analyze a podcast RSS feed's publishing schedule, episode intervals, average duration, and recent activity."""
    try:
        normalized_url, _, channel = await _load_feed(feed_url)
    except (ValueError, _FetchError) as exc:
        return _json({"error": str(exc)})

    cap = _clamp(sample_limit, MIN_SAMPLE_LIMIT, MAX_SAMPLE_LIMIT)
    meta = _extract_channel_meta(channel)
    items = channel.findall("item")

    parsed_items = [
        (
            _parse_pubdate(_text(item.find("pubDate"))),
            _parse_duration(_text(item.find(f"{{{_NS_ITUNES}}}duration"))),
            idx,
        )
        for idx, item in enumerate(items)
    ]
    # Sort dated items newest-first while preserving original feed order for ties and undated items.
    parsed_items.sort(key=lambda entry: (entry[0] is None, -(entry[0].timestamp()) if entry[0] else 0.0, entry[2]))
    sampled = parsed_items[:cap]

    dated = [entry[0] for entry in sampled if entry[0] is not None]
    durations = [entry[1] for entry in sampled if entry[1] is not None and entry[1] > 0]

    latest = dated[0] if dated else None
    oldest = dated[-1] if dated else None
    now = datetime.now(timezone.utc)
    days_since_last = round(max(0.0, (now - latest).total_seconds() / 86400.0), 1) if latest else None

    gaps = [(dated[i] - dated[i + 1]).total_seconds() / 86400.0 for i in range(len(dated) - 1)]
    avg_gap = round(sum(gaps) / len(gaps), 1) if gaps else None
    median_gap = round(statistics.median(gaps), 1) if gaps else None
    avg_duration_min = round((sum(durations) / len(durations)) / 60.0, 1) if durations else None

    return _json({
        "feed_url": normalized_url,
        "title": meta["title"],
        "total_episodes_in_feed": len(items),
        "analyzed_episodes": len(sampled),
        "dated_episodes": len(dated),
        "latest_episode_iso": _to_iso(latest),
        "oldest_analyzed_iso": _to_iso(oldest),
        "days_since_last_episode": days_since_last,
        "avg_days_between_episodes": avg_gap,
        "median_days_between_episodes": median_gap,
        "estimated_frequency": _estimate_frequency(gaps),
        "avg_duration_minutes": avg_duration_min,
        "is_active_90d": bool(days_since_last is not None and days_since_last <= 90.0),
        "has_owner_email": bool(meta["owner_email"]),
    })


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
