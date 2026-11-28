"""Core data model: one normalized announcement of a bug-bounty program."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, asdict
from urllib.parse import urlparse


def _normalize_url(url: str) -> str:
    if not url:
        return ""
    p = urlparse(url.strip())
    host = (p.netloc or "").lower()
    path = (p.path or "").rstrip("/")
    return f"{host}{path}"


def canonical_id(title: str, url: str) -> str:
    """Stable identity for an announcement: same program + same link = same id."""
    basis = f"{_normalize_url(url)}|{re.sub(r'\s+', ' ', (title or '').strip().lower())}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]


@dataclass
class Announcement:
    title: str
    url: str = ""
    source: str = ""
    published_at: str = ""          # ISO date string if the source provides one
    summary: str = ""               # free text the scorer reads (body/abstract)
    raw: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return canonical_id(self.title, self.url)

    @property
    def text(self) -> str:
        """Everything the memory embedding and the scorer look at."""
        return f"{self.title}\n{self.summary}".strip()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Announcement":
        return cls(
            title=d.get("title", ""),
            url=d.get("url", ""),
            source=d.get("source", ""),
            published_at=d.get("published_at", ""),
            summary=d.get("summary", ""),
            raw=d.get("raw", {}) or {},
        )
