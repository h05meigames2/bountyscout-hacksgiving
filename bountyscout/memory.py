"""Long-term memory: "have I seen this program before?"

One interface, two implementations with identical semantics:

- ``PineconeMemory`` — the real long-term memory. Vectors live in a Pinecone
  index; exact dedupe is a fetch by id, near-duplicate detection is a
  similarity query. Point ``PINECONE_API_BASE_URL`` / ``PINECONE_INDEX_HOST``
  at the Sprites Pinecone connector gateway and the same code runs inside a
  Sprite with no Pinecone key on the box. (Index *deletion* is blocked by the
  connector by design; the agent only needs fetch/query/upsert.)
- ``LocalMemory`` — a JSON file in the state directory. Same embeddings, same
  cosine threshold; used for the demo, for offline runs, and as the fallback
  whenever Pinecone is not configured.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import requests

from . import embed
from .config import Config
from .models import Announcement


@dataclass
class Match:
    kind: str               # "exact" | "similar"
    matched_id: str
    matched_title: str
    similarity: float       # 1.0 for exact


class LocalMemory:
    name = "local"

    def __init__(self, path: Path, threshold: float = 0.92):
        self.path = Path(path)
        self.threshold = threshold
        self._records: dict[str, dict] = {}
        if self.path.exists():
            self._records = json.loads(self.path.read_text())

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._records, indent=1))

    def seen(self, ann: Announcement) -> Match | None:
        if ann.id in self._records:
            r = self._records[ann.id]
            return Match("exact", ann.id, r["title"], 1.0)
        vec = embed.embed(ann.text, ann.title)
        best: tuple[float, str] | None = None
        for rid, r in self._records.items():
            sim = embed.cosine(vec, r["embedding"])
            if best is None or sim > best[0]:
                best = (sim, rid)
        if best and best[0] >= self.threshold:
            return Match("similar", best[1], self._records[best[1]]["title"], round(best[0], 3))
        return None

    def remember(self, ann: Announcement, score: int | None = None) -> None:
        self._records[ann.id] = {
            "title": ann.title,
            "url": ann.url,
            "source": ann.source,
            "score": score,
            "embedding": embed.embed(ann.text, ann.title),
        }
        self._save()

    def count(self) -> int:
        return len(self._records)


class PineconeMemory:
    name = "pinecone"

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.threshold = cfg.dedupe_threshold
        self.host = cfg.pinecone_index_host or self._resolve_host()

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.cfg.pinecone_api_key:
            h["Api-Key"] = self.cfg.pinecone_api_key
        return h

    def _resolve_host(self) -> str:
        url = f"{self.cfg.pinecone_control_url}/indexes/{self.cfg.pinecone_index}"
        resp = requests.get(url, headers=self._headers(), timeout=30)
        resp.raise_for_status()
        host = resp.json()["host"]
        return host if host.startswith("http") else f"https://{host}"

    def seen(self, ann: Announcement) -> Match | None:
        ns = self.cfg.pinecone_namespace
        resp = requests.get(
            f"{self.host}/vectors/fetch",
            params={"ids": ann.id, "namespace": ns},
            headers=self._headers(), timeout=30,
        )
        resp.raise_for_status()
        if ann.id in (resp.json().get("vectors") or {}):
            return Match("exact", ann.id, ann.title, 1.0)
        vec = embed.embed(ann.text, ann.title)
        resp = requests.post(
            f"{self.host}/query",
            headers=self._headers(), timeout=30,
            json={"vector": vec, "topK": 1, "namespace": ns, "includeMetadata": True},
        )
        resp.raise_for_status()
        matches = resp.json().get("matches") or []
        if matches and matches[0]["score"] >= self.threshold:
            m = matches[0]
            title = (m.get("metadata") or {}).get("title", "")
            return Match("similar", m["id"], title, round(float(m["score"]), 3))
        return None

    def remember(self, ann: Announcement, score: int | None = None) -> None:
        vec = embed.embed(ann.text, ann.title)
        resp = requests.post(
            f"{self.host}/vectors/upsert",
            headers=self._headers(), timeout=30,
            json={
                "namespace": self.cfg.pinecone_namespace,
                "vectors": [{
                    "id": ann.id,
                    "values": vec,
                    "metadata": {"title": ann.title[:200], "url": ann.url, "score": score or 0},
                }],
            },
        )
        resp.raise_for_status()

    def count(self) -> int:
        resp = requests.post(f"{self.host}/describe_index_stats",
                             headers=self._headers(), json={}, timeout=30)
        resp.raise_for_status()
        ns = resp.json().get("namespaces", {}).get(self.cfg.pinecone_namespace, {})
        return int(ns.get("vectorCount", 0))


def build_memory(cfg: Config, state_dir: Path, force_local: bool = False):
    """Pinecone when configured, local JSON memory otherwise."""
    if cfg.pinecone_configured and not force_local:
        try:
            return PineconeMemory(cfg)
        except Exception as exc:  # fall back rather than die: memory must not kill the loop
            print(f"[memory] Pinecone unavailable ({exc}); falling back to local memory")
    return LocalMemory(Path(state_dir) / "memory.json", threshold=cfg.dedupe_threshold)
