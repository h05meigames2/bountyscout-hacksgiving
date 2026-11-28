"""Judgment: score an announcement against the researcher's criteria profile.

Deterministic rules do the heavy lifting — every point is explained, so the
digest can say *why* a program scored the way it did. An optional LLM (see
llm.py) can blend in at 30% weight, but the rules score alone is the product:
it works offline, in the demo, and with no model key anywhere.

Criteria profile (what a solo hunter with no budget wants):
  + direct submission channel (own security@ email) over third-party platforms
  + free to enter — no deposit, stake, submission fee, or credits to buy
  + cash / stablecoin rewards over project-token rewards
  + KYC only at payout over upfront KYC
  + testnet / sandbox testing available
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Announcement

BASE_SCORE = 10

_AMOUNT_RE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?(k|m|million|thousand)?(?![a-z])", re.I)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PLATFORMS = ("bugcrowd", "hackerone", "immunefi", "cantina", "sherlock", "code4rena", "hackenproof")
_ENTRY_COST = ("deposit required", "stake required", "staking required", "submission fee",
               "pay to submit", "credits required", "purchase required", "entry fee")
_FREE_ENTRY = ("no fee", "free to submit", "no deposit", "no submission fee", "free to enter")
_KYC_PAYOUT = ("kyc at payout", "kyc only at payout", "identity verification at payout",
               "kyc is only required at payout", "kyc only when you win")
_KYC_UPFRONT = ("kyc required to register", "kyc required to participate", "upfront kyc",
                "kyc before you can", "must complete kyc to")
_TOKEN_PAY = ("paid in $", "rewards in $", "paid in the project", "paid in project tokens",
              "rewards are paid in", "bounties in $", "vesting")


@dataclass
class ScoreResult:
    score: int
    grade: str                       # "STRONG MATCH" | "WORTH A LOOK" | "WEAK"
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


def grade_for(score: int, alert_score: int = 70) -> str:
    if score >= alert_score:
        return "STRONG MATCH"
    if score >= 45:
        return "WORTH A LOOK"
    return "WEAK"


def _max_amount_usd(text: str) -> float:
    best = 0.0
    for m in _AMOUNT_RE.finditer(text):
        val = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").lower()
        if unit in ("k", "thousand"):
            val *= 1_000
        elif unit in ("m", "million"):
            val *= 1_000_000
        best = max(best, val)
    return best


def rules_score(ann: Announcement) -> ScoreResult:
    text = ann.text
    low = text.lower()
    score = BASE_SCORE
    reasons: list[str] = []
    flags: list[str] = []

    # --- reward size & currency ---
    amount = _max_amount_usd(text)
    if amount >= 50_000:
        score += 25; reasons.append(f"large cash prize (up to ${amount:,.0f})")
    elif amount >= 10_000:
        score += 20; reasons.append(f"solid cash prize (up to ${amount:,.0f})")
    elif amount >= 1_000:
        score += 14; reasons.append(f"cash prize up to ${amount:,.0f}")
    elif amount > 0:
        score += 8; reasons.append(f"small cash prize (${amount:,.0f})")
    if any(p in low for p in _TOKEN_PAY) and amount == 0:
        score -= 10; flags.append("rewards appear to be project tokens, not cash")

    # --- submission channel ---
    emails = _EMAIL_RE.findall(text)
    security_email = next((e for e in emails if e.lower().startswith("security@")), None)
    if security_email:
        score += 20; reasons.append(f"direct submission via {security_email}")
    elif emails:
        score += 10; reasons.append("direct submission via email")
    platform = next((p for p in _PLATFORMS if p in low), None)
    if platform:
        score += 6; reasons.append(f"runs on {platform} (platform, not direct)")
        if security_email:
            score -= 6  # direct email exists; platform mention is secondary

    # --- cost of entry ---
    # Negation guard: strip "no submission fee"-style phrases first, so they
    # don't trip the bare "submission fee" barrier pattern.
    cleaned = low
    for p in _FREE_ENTRY:
        cleaned = cleaned.replace(p, " ")
    cost = next((p for p in _ENTRY_COST if p in cleaned), None)
    if cost:
        score -= 20; flags.append(f"entry barrier: '{cost}'")
    if any(p in low for p in _FREE_ENTRY):
        score += 12; reasons.append("free to enter")

    # --- KYC timing ---
    if any(p in low for p in _KYC_PAYOUT):
        score += 10; reasons.append("KYC only at payout")
    if any(p in low for p in _KYC_UPFRONT):
        score -= 8; flags.append("upfront KYC required")

    # --- testing surface ---
    if "testnet" in low or "sandbox" in low:
        score += 8; reasons.append("testnet/sandbox testing available")
    if "scope" in low:
        score += 5; reasons.append("scope is spelled out")

    score = max(0, min(100, score))
    return ScoreResult(score=score, grade=grade_for(score), reasons=reasons, flags=flags)


def score_announcement(ann: Announcement, llm=None, alert_score: int = 70) -> ScoreResult:
    result = rules_score(ann)
    if llm is not None:
        judged = llm.score(ann)
        if judged is not None:
            llm_score, rationale = judged
            blended = round(0.7 * result.score + 0.3 * llm_score)
            result.reasons.append(f"LLM assist ({llm_score}/100): {rationale}")
            result.score = max(0, min(100, blended))
            result.grade = grade_for(result.score, alert_score)
    return result
