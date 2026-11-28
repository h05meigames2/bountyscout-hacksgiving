"""Optional LLM judgment assist.

Any OpenAI-compatible chat endpoint works: point ``LLM_BASE_URL`` at the
Sprites Ollama connector gateway (``https://api.sprites.dev/v1/gateway/ollama/
<connection_id>/v1``) with a dummy key, or at OpenRouter / a local Ollama.
The LLM only *adjusts* the deterministic rules score (30% weight) and adds a
one-line rationale. If it is unconfigured or fails, scoring is rules-only —
the demo never depends on a model key.
"""
from __future__ import annotations

import json

import requests

from .models import Announcement

_PROMPT = """You are screening a bug bounty program announcement for a solo
security researcher. Criteria: direct submission channel (own email/portal)
beats third-party platforms; free to enter (no deposit, stake, or submission
fee); rewards in cash/stablecoins beat project tokens; KYC only at payout
beats upfront KYC; a testnet or sandbox beats mainnet-only testing.

Announcement:
Title: {title}
Text: {text}

Reply with ONLY a JSON object: {{"score": <0-100 integer>, "rationale": "<one short sentence>"}}"""


class LLMClient:
    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def score(self, ann: Announcement) -> tuple[int, str] | None:
        try:
            resp = requests.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}",
                         "Content-Type": "application/json"},
                json={
                    "model": self.model,
                    "messages": [{"role": "user",
                                  "content": _PROMPT.format(title=ann.title, text=ann.text[:2500])}],
                    "temperature": 0.1,
                },
                timeout=60,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            start, end = content.find("{"), content.rfind("}")
            data = json.loads(content[start:end + 1])
            return int(data["score"]), str(data.get("rationale", ""))[:200]
        except Exception:
            return None


def build_llm(cfg) -> LLMClient | None:
    if cfg.llm_configured:
        return LLMClient(cfg.llm_base_url, cfg.llm_api_key, cfg.llm_model)
    return None
