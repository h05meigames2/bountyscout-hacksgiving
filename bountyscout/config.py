"""Environment-driven configuration.

Every connector is configured the same way: a base URL + (optionally) a key.
That is deliberate — inside a Fly.io Sprite the base URL is pointed at the
Sprites connector gateway (https://api.sprites.dev/v1/gateway/<provider>/<id>)
and the key stays empty, because the gateway attaches the real credential and
the Sprite never holds it. Outside a Sprite, the same code talks to the
provider directly with a personal API key. With no keys at all, BountyScout
falls back to mock/local components so the full loop runs anywhere.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Config:
    state_dir: str = "state"
    poll_interval_seconds: int = 3600
    dedupe_threshold: float = 0.92
    alert_score: int = 70

    # --- Apify (perception) ---
    apify_token: str = ""
    apify_base_url: str = "https://api.apify.com"   # gateway URL on a Sprite
    apify_actor_id: str = "apify/website-content-crawler"
    source_urls: tuple[str, ...] = ()                # web/X pages the actor reads

    # --- Pinecone (long-term memory) ---
    pinecone_api_key: str = ""
    pinecone_index: str = "bountyscout-memory"
    pinecone_index_host: str = ""                    # data-plane host override
    pinecone_control_url: str = "https://api.pinecone.io"  # gateway URL on a Sprite
    pinecone_namespace: str = "bountyscout"

    # --- Optional LLM (judgment assist; rules scorer always works alone) ---
    llm_base_url: str = ""       # any OpenAI-compatible endpoint (e.g. Ollama gateway)
    llm_api_key: str = "not-needed"
    llm_model: str = ""

    @classmethod
    def from_env(cls) -> "Config":
        urls = tuple(
            u.strip() for u in _env("BOUNTYSCOUT_SOURCES").split(",") if u.strip()
        )
        return cls(
            state_dir=_env("BOUNTYSCOUT_STATE_DIR", "state"),
            poll_interval_seconds=int(_env("BOUNTYSCOUT_POLL_INTERVAL", "3600") or 3600),
            dedupe_threshold=float(_env("BOUNTYSCOUT_DEDUPE_THRESHOLD", "0.92") or 0.92),
            alert_score=int(_env("BOUNTYSCOUT_ALERT_SCORE", "70") or 70),
            apify_token=_env("APIFY_TOKEN"),
            apify_base_url=_env("APIFY_BASE_URL", "https://api.apify.com"),
            apify_actor_id=_env("APIFY_ACTOR_ID", "apify/website-content-crawler"),
            source_urls=urls,
            pinecone_api_key=_env("PINECONE_API_KEY"),
            pinecone_index=_env("PINECONE_INDEX", "bountyscout-memory"),
            pinecone_index_host=_env("PINECONE_INDEX_HOST"),
            pinecone_control_url=_env("PINECONE_API_BASE_URL", "https://api.pinecone.io"),
            pinecone_namespace=_env("PINECONE_NAMESPACE", "bountyscout"),
            llm_base_url=_env("LLM_BASE_URL"),
            llm_api_key=_env("LLM_API_KEY", "not-needed"),
            llm_model=_env("LLM_MODEL"),
        )

    @property
    def apify_configured(self) -> bool:
        # Direct mode needs a token; gateway mode is identified by the base URL.
        return bool(self.apify_token) or "api.sprites.dev" in self.apify_base_url

    @property
    def pinecone_configured(self) -> bool:
        return bool(self.pinecone_api_key) or "api.sprites.dev" in self.pinecone_control_url

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_model)
