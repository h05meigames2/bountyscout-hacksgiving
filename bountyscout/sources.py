"""Perception: where announcements come from.

One small interface (``fetch() -> list[Announcement]``) with two
implementations:

- ``ApifySource`` — runs an Apify Actor through the Apify REST API and reads
  its dataset. Point ``APIFY_BASE_URL`` at the Sprites Apify connector gateway
  and the same code runs inside a Sprite with no token on the box.
- ``MockSource`` — bundled sample data, so the whole agent loop and the demo
  run with zero setup.
"""
from __future__ import annotations

import json
from pathlib import Path

import requests

from .config import Config
from .models import Announcement

DATA_DIR = Path(__file__).parent / "data"


def _pick(item: dict, *names: str) -> str:
    for n in names:
        v = item.get(n)
        if v:
            return str(v)
    return ""


def normalize_item(item: dict, default_source: str = "") -> Announcement:
    """Map the loosely-typed dataset items different actors emit onto the model."""
    title = _pick(item, "title", "headline", "name", "text_title")
    url = _pick(item, "url", "link", "canonicalUrl", "pageUrl")
    body = _pick(item, "summary", "text", "content", "description", "body", "markdown", "tweet_text")
    published = _pick(item, "publishedAt", "date", "createdAt", "timestamp", "scrapedAt")
    source = _pick(item, "source", "site", "author") or default_source
    if not title and body:
        title = body.split("\n")[0][:110]
    return Announcement(
        title=title.strip(),
        url=url.strip(),
        source=source,
        published_at=published,
        summary=body.strip(),
        raw=item,
    )


class MockSource:
    name = "mock"

    def __init__(self, items: list[dict] | None = None):
        if items is None:
            items = json.loads((DATA_DIR / "sample_announcements.json").read_text())
        self._items = items

    def fetch(self) -> list[Announcement]:
        return [normalize_item(it, default_source="mock-feed") for it in self._items]


class ApifySource:
    """Runs an Apify Actor synchronously and reads the resulting dataset items."""

    name = "apify"

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def fetch(self) -> list[Announcement]:
        actor = self.cfg.apify_actor_id.replace("/", "~")
        url = f"{self.cfg.apify_base_url}/v2/acts/{actor}/run-sync-get-dataset-items"
        params = {}
        if self.cfg.apify_token:
            params["token"] = self.cfg.apify_token
        payload: dict = {}
        if self.cfg.source_urls:
            payload["startUrls"] = [{"url": u} for u in self.cfg.source_urls]
        resp = requests.post(url, params=params, json=payload, timeout=300)
        resp.raise_for_status()
        items = resp.json()
        if isinstance(items, dict):  # defensive: some actors wrap items
            items = items.get("items", [])
        return [normalize_item(it, default_source="apify") for it in items if it]
