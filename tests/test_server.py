from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
import socket
from typing import Callable

import httpx
import pytest

from podcast_rss_mcp import server

PODCAST_KEYS = {
    "id",
    "title",
    "artist",
    "feed_url",
    "primary_genre",
    "genres",
    "track_count",
    "release_date",
    "country",
    "artwork_url",
    "store_url",
}

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:podcast="https://podcastindex.org/namespace/1.0"
     xmlns:atom="http://www.w3.org/2005/Atom"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Builders Radio</title>
    <atom:link href="https://feeds.example.com/builders.xml" rel="self" type="application/rss+xml" />
    <atom:link href="https://buildersradio.example.org" rel="alternate" type="text/html" />
    <description><![CDATA[<p>Weekly chats &amp; stories<script>alert(1)</script>. Follow us on <a href="https://x.com/buildersradio">X</a>, https://youtube.com/@buildersradio., and https://builders.substack.com. Email hello@buildersradio.org or noreply@buildersradio.org or demo@example.com.</p>]]></description>
    <language>en-us</language>
    <managingEditor>editor@buildersradio.org (Alex Rivera)</managingEditor>
    <webMaster>podcasts@apple.com</webMaster>
    <itunes:author>Alex Rivera</itunes:author>
    <itunes:explicit>false</itunes:explicit>
    <itunes:image href="https://cdn.example.com/cover.jpg" />
    <itunes:category text="Technology">
      <itunes:category text="Software How-To" />
    </itunes:category>
    <itunes:owner>
      <itunes:name>Alex Rivera</itunes:name>
      <itunes:email>HELLO@buildersradio.org</itunes:email>
    </itunes:owner>
    <podcast:person href="https://github.com/buildersradio">Alex Rivera</podcast:person>
    <podcast:socialInteract uri="https://twitter.com/buildersradio/" protocol="twitter" />
    <item>
      <title>Episode 3: Shipping Fast</title>
      <pubDate>Tue, 10 Dec 2026 12:00:00 +0000</pubDate>
      <itunes:duration>01:02:03</itunes:duration>
      <guid>ep-3</guid>
      <link>https://buildersradio.example.org/ep-3</link>
      <enclosure url="https://cdn.example.com/ep3.mp3" type="audio/mpeg" length="12345" />
      <itunes:summary>&lt;p&gt;Notes &amp;amp; &lt;b&gt;links&lt;/b&gt;.&lt;/p&gt;</itunes:summary>
    </item>
    <item>
      <title>Episode 2: Systems</title>
      <pubDate>Tue, 03 Dec 2026 14:30:00 +0200</pubDate>
      <itunes:duration>45:30</itunes:duration>
      <guid>ep-2</guid>
      <enclosure url="https://cdn.example.com/ep2.m4a" type="audio/mp4" length="9999" />
      <description>Plain description.</description>
    </item>
    <item>
      <title>Episode 1: Pilot</title>
      <pubDate>Tue, 26 Nov 2026 12:00:00 GMT</pubDate>
      <itunes:duration>1800</itunes:duration>
      <guid>ep-1</guid>
    </item>
  </channel>
</rss>
"""


def _patch_network(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    resolved_ip: str = "93.184.216.34",
) -> None:
    def fake_getaddrinfo(host: str, port: int, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (resolved_ip, port))]

    def fake_client(timeout: float = server.REQUEST_TIMEOUT) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            headers={"User-Agent": server.USER_AGENT},
            timeout=timeout,
            follow_redirects=False,
        )

    monkeypatch.setattr(server.socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(server, "_client", fake_client)


def _build_cadence_rss(day_offsets: list[int], durations: list[str] | None = None, owner_email: str = "") -> str:
    now = datetime.now(timezone.utc)
    items: list[str] = []
    for i, offset in enumerate(day_offsets):
        dt = now - timedelta(days=offset)
        dur_tag = f"<itunes:duration>{durations[i]}</itunes:duration>" if durations and i < len(durations) else ""
        items.append(f"<item><title>Ep {i}</title><pubDate>{format_datetime(dt)}</pubDate>{dur_tag}</item>")
    owner_tag = f"<itunes:owner><itunes:email>{owner_email}</itunes:email></itunes:owner>" if owner_email else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">'
        f"<channel><title>Cadence Show</title>{owner_tag}{''.join(items)}</channel></rss>"
    )


def test_search_podcasts_itunes_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_ua: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_ua.append(req.headers["user-agent"])
        assert req.url.host == "itunes.apple.com"
        assert req.url.params["media"] == "podcast"
        assert req.url.params["entity"] == "podcast"
        assert req.url.params["country"] == "GB"
        assert req.url.params["limit"] == "5"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "collectionId": 42,
                        "collectionName": "Builders Radio",
                        "artistName": "Alex Rivera",
                        "feedUrl": "https://feeds.example.com/builders.xml",
                        "primaryGenreName": "Technology",
                        "genres": ["Technology", "Podcasts"],
                        "trackCount": 120,
                        "releaseDate": "2026-12-10T12:00:00Z",
                        "country": "GBR",
                        "artworkUrl600": "https://cdn.example.com/600.jpg",
                        "collectionViewUrl": "https://podcasts.apple.com/gb/podcast/id42",
                    }
                ]
            },
        )

    _patch_network(monkeypatch, handler)
    res = json.loads(asyncio.run(server.search_podcasts("builders", limit=5, country="gb")))
    assert seen_ua == [server.USER_AGENT]
    assert res["source"] == "itunes"
    assert res["country"] == "GB"
    assert res["count"] == 1
    assert res["warnings"] == []
    item = res["podcasts"][0]
    assert set(item.keys()) == PODCAST_KEYS
    assert item["id"] == 42
    assert item["feed_url"] == "https://feeds.example.com/builders.xml"
    assert item["track_count"] == 120
    assert item["artwork_url"] == "https://cdn.example.com/600.jpg"


def test_search_podcasts_fyyd_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.url.host, str(req.url.params)))
        if req.url.host == "itunes.apple.com":
            return httpx.Response(503)
        if req.url.host == "api.fyyd.de" and "title=" in str(req.url.params):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": 99,
                        "title": "Fallback Pod",
                        "author": "Jane Doe",
                        "xmlURL": "https://feeds.example.com/fallback.xml",
                        "categories": [63],
                        "episode_count": 15,
                        "lastpub": "2026-12-01T10:00:00+00:00",
                        "imgURL": "https://cdn.example.com/fb.png",
                        "url_fyyd": "https://fyyd.de/podcast/fallback/0",
                    }
                ]
            },
        )

    _patch_network(monkeypatch, handler)
    res = json.loads(asyncio.run(server.search_podcasts("fallback", limit=10)))
    assert res["source"] == "fyyd"
    assert res["count"] == 1
    assert res["podcasts"][0]["title"] == "Fallback Pod"
    assert res["podcasts"][0]["feed_url"] == "https://feeds.example.com/fallback.xml"
    assert any("fyyd" in w.lower() for w in res["warnings"])
    assert len(calls) == 3


def test_search_podcasts_empty_query_and_clamping(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "error" in json.loads(asyncio.run(server.search_podcasts("   ")))

    seen: list[tuple[str, str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.params["limit"], req.url.params["country"]))
        return httpx.Response(200, json={"results": []})

    _patch_network(monkeypatch, handler)
    asyncio.run(server.search_podcasts("test", limit=500, country="USA"))
    asyncio.run(server.search_podcasts("test", limit=-4, country="12"))
    assert seen == [("50", "US"), ("1", "US")]


def test_get_podcast_feed_parsing_and_durations(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "feeds.example.com":
            return httpx.Response(301, headers={"Location": "https://cdn-feeds.example.com/builders.xml"})
        return httpx.Response(200, content=SAMPLE_RSS.encode("utf-8"), headers={"Content-Type": "application/rss+xml"})

    _patch_network(monkeypatch, handler)
    res = json.loads(asyncio.run(server.get_podcast_feed("https://feeds.example.com/builders.xml", max_episodes=2)))
    assert res["feed_url"] == "https://feeds.example.com/builders.xml"
    assert res["final_url"] == "https://cdn-feeds.example.com/builders.xml"
    assert res["title"] == "Builders Radio"
    assert res["website_url"] == "https://buildersradio.example.org"
    assert res["language"] == "en-us"
    assert res["author"] == "Alex Rivera"
    assert res["owner_name"] == "Alex Rivera"
    assert res["owner_email"] == "HELLO@buildersradio.org"
    assert res["categories"] == ["Technology", "Software How-To"]
    assert res["explicit"] is False
    assert res["image_url"] == "https://cdn.example.com/cover.jpg"
    assert "alert(1)" not in res["description"]
    assert "Weekly chats & stories" in res["description"]
    assert res["total_episodes_in_feed"] == 3
    assert len(res["episodes"]) == 2

    ep3, ep2 = res["episodes"]
    assert ep3["published_iso"] == "2026-12-10T12:00:00Z"
    assert ep3["duration_raw"] == "01:02:03"
    assert ep3["duration_seconds"] == 3723
    assert ep3["audio_url"] == "https://cdn.example.com/ep3.mp3"
    assert ep3["audio_type"] == "audio/mpeg"
    assert ep3["summary"] == "Notes & links."

    assert ep2["published_iso"] == "2026-12-03T12:30:00Z"
    assert ep2["duration_seconds"] == 2730

    assert server._parse_duration("1800") == 1800
    assert server._parse_duration("00:05:10.4") == 310
    assert server._parse_duration("-5") is None
    assert server._parse_duration("bad") is None


def test_get_podcast_feed_zero_max_episodes(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_network(monkeypatch, lambda req: httpx.Response(200, content=SAMPLE_RSS.encode("utf-8")))
    res = json.loads(asyncio.run(server.get_podcast_feed("https://feeds.example.com/builders.xml", max_episodes=0)))
    assert res["total_episodes_in_feed"] == 3
    assert res["episodes"] == []


def test_extract_podcast_contacts_filtering_and_socials(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_network(monkeypatch, lambda req: httpx.Response(200, content=SAMPLE_RSS.encode("utf-8")))
    res = json.loads(asyncio.run(server.extract_podcast_contacts("https://feeds.example.com/builders.xml")))
    assert res["owner_name"] == "Alex Rivera"
    assert res["owner_email"] == "HELLO@buildersradio.org"
    assert res["managing_editor"] == "editor@buildersradio.org (Alex Rivera)"
    assert res["webmaster"] == "podcasts@apple.com"
    assert res["emails_found"] == ["hello@buildersradio.org", "editor@buildersradio.org"]
    assert res["social_links"] == [
        "https://twitter.com/buildersradio/",
        "https://github.com/buildersradio",
        "https://x.com/buildersradio",
        "https://youtube.com/@buildersradio",
        "https://builders.substack.com",
    ]
    assert "public" in res["note"].lower()

    # Host-platform and boilerplate emails are excluded.
    filtered = server._extract_emails([
        "user@anchor.fm",
        "host@buzzsprout.com",
        "NO-REPLY@show.com",
        "banner@2x.png",
        "podcasts@apple.com",
        "team@realshow.io",
    ])
    assert filtered == ["team@realshow.io"]


@pytest.mark.parametrize(
    ("offsets", "expected_freq", "expected_active"),
    [
        ([1, 2, 3, 4, 5], "daily", True),
        ([1, 4, 7, 10, 13], "multiple_weekly", True),
        ([3, 10, 17, 24, 31], "weekly", True),
        ([5, 19, 33, 47], "biweekly", True),
        ([10, 40, 70, 100], "monthly", True),
        ([120, 210, 300, 390], "quarterly_or_slower", False),
        ([2, 4, 90, 92, 95, 220], "irregular", True),
        ([5, 12], "insufficient_data", True),
    ],
)
def test_analyze_podcast_cadence_buckets(
    monkeypatch: pytest.MonkeyPatch,
    offsets: list[int],
    expected_freq: str,
    expected_active: bool,
) -> None:
    rss = _build_cadence_rss(offsets, owner_email="hi@show.org")
    _patch_network(monkeypatch, lambda req: httpx.Response(200, content=rss.encode("utf-8")))
    res = json.loads(asyncio.run(server.analyze_podcast_cadence("https://feeds.example.com/feed.xml")))
    assert res["estimated_frequency"] == expected_freq
    assert res["is_active_90d"] is expected_active
    assert res["has_owner_email"] is True
    assert res["dated_episodes"] == len(offsets)


def test_analyze_podcast_cadence_unsorted_and_duration_math(monkeypatch: pytest.MonkeyPatch) -> None:
    # Feed listed oldest-first; cadence analyzer should sort newest-first and clamp sample_limit=5.
    offsets = [70, 63, 56, 49, 42, 35, 28, 21, 14, 7]
    rss = _build_cadence_rss(offsets, durations=["60:00"] * 5 + ["30:00"] * 5)
    _patch_network(monkeypatch, lambda req: httpx.Response(200, content=rss.encode("utf-8")))
    res = json.loads(asyncio.run(server.analyze_podcast_cadence("https://feeds.example.com/feed.xml", sample_limit=1)))
    assert res["total_episodes_in_feed"] == 10
    assert res["analyzed_episodes"] == 5
    assert res["avg_days_between_episodes"] == 7.0
    assert res["median_days_between_episodes"] == 7.0
    assert res["avg_duration_minutes"] == 30.0
    assert res["estimated_frequency"] == "weekly"
    assert res["has_owner_email"] is False


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "not-a-url",
        "ftp://feeds.example.com/feed.xml",
        "file:///etc/passwd",
        "http://localhost/feed.xml",
        "https://sub.localhost/feed.xml",
        "http://127.0.0.1/feed.xml",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/feed.xml",
        "http://172.16.0.1/feed.xml",
        "http://192.168.1.10/feed.xml",
        "http://0.0.0.0/feed.xml",
        "http://[::1]/feed.xml",
        "http://[::ffff:127.0.0.1]/feed.xml",
        "https://pod.local/feed.xml",
        "https://pod.internal/feed.xml",
        "https://feeds.example.com:8080/feed.xml",
        "https://user:pass@feeds.example.com/feed.xml",
        "http://metadata/feed.xml",
    ],
)
def test_ssrf_blocks_non_public_urls(bad_url: str) -> None:
    res = json.loads(asyncio.run(server.get_podcast_feed(bad_url)))
    assert "error" in res


def test_ssrf_blocks_dns_private_and_private_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_called(req: httpx.Request) -> httpx.Response:
        raise AssertionError("Should not contact private target")

    _patch_network(monkeypatch, fail_if_called, resolved_ip="10.20.30.40")
    dns_res = json.loads(asyncio.run(server.get_podcast_feed("https://rebind.example.com/feed.xml")))
    assert "non-public" in dns_res["error"].lower()

    def redirect_handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "feeds.example.com":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
        raise AssertionError("Should not follow redirect to private IP")

    _patch_network(monkeypatch, redirect_handler, resolved_ip="93.184.216.34")
    redir_res = json.loads(asyncio.run(server.get_podcast_feed("https://feeds.example.com/feed.xml")))
    assert "non-public" in redir_res["error"].lower()


@pytest.mark.parametrize(
    "payload",
    [
        b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><rss><channel><title>&xxe;</title></channel></rss>',
        b'<?xml version="1.0"?><!doctype html><rss><channel><title>x</title></channel></rss>',
        b'<?xml version="1.0"?><!ENTITY foo "bar"><rss><channel><title>x</title></channel></rss>',
        '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE rss><rss><channel/></rss>'.encode("utf-16"),
    ],
)
def test_xxe_doctype_and_entity_rejected(monkeypatch: pytest.MonkeyPatch, payload: bytes) -> None:
    def forbidden_fromstring(*args, **kwargs):
        raise AssertionError("ET.fromstring must not be called on DOCTYPE/ENTITY payloads")

    monkeypatch.setattr(server.ET, "fromstring", forbidden_fromstring)
    _patch_network(monkeypatch, lambda req: httpx.Response(200, content=payload))
    res = json.loads(asyncio.run(server.get_podcast_feed("https://feeds.example.com/xxe.xml")))
    assert "doctype" in res["error"].lower() or "entity" in res["error"].lower()


def test_body_size_limit_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    oversized = b"<rss><channel>" + (b"a" * (server.MAX_FEED_BYTES + 10)) + b"</channel></rss>"
    _patch_network(monkeypatch, lambda req: httpx.Response(200, content=oversized))
    res = json.loads(asyncio.run(server.get_podcast_feed("https://feeds.example.com/huge.xml")))
    assert "5 mb" in res["error"].lower()

    # Also rejected via streamed chunks when Content-Length is absent.
    class HugeStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            chunk = b"x" * (1024 * 1024)
            for _ in range(6):
                yield chunk

    _patch_network(monkeypatch, lambda req: httpx.Response(200, stream=HugeStream()))
    res_stream = json.loads(asyncio.run(server.get_podcast_feed("https://feeds.example.com/stream.xml")))
    assert "5 mb" in res_stream["error"].lower()


def test_http_404_and_429_single_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0
    slept: list[float] = []

    async def fake_sleep(delay: float) -> None:
        slept.append(delay)

    monkeypatch.setattr(server.asyncio, "sleep", fake_sleep)

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        if req.url.host == "missing.example.com":
            return httpx.Response(404)
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "99"})
        return httpx.Response(200, content=SAMPLE_RSS.encode("utf-8"))

    _patch_network(monkeypatch, handler)
    assert "404" in json.loads(asyncio.run(server.get_podcast_feed("https://missing.example.com/feed.xml")))["error"]

    ok = json.loads(asyncio.run(server.get_podcast_feed("https://retry.example.com/feed.xml")))
    assert calls == 2
    assert slept == [server.MAX_RETRY_AFTER]
    assert ok["title"] == "Builders Radio"
