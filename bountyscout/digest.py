"""Reporting: turn one poll cycle into a digest + instant-alert entries."""
from __future__ import annotations

from .models import Announcement
from .scoring import ScoreResult


def render_digest(date_str: str,
                  new_items: list[tuple[Announcement, ScoreResult]],
                  dupes: list[tuple[Announcement, object]],
                  scanned: int,
                  alert_score: int = 70) -> str:
    new_items = sorted(new_items, key=lambda t: t[1].score, reverse=True)
    alerts = [(a, s) for a, s in new_items if s.score >= alert_score]

    lines = [
        f"# BountyScout Digest — {date_str}",
        "",
        f"Scanned {scanned} announcements · {len(new_items)} new · "
        f"{len(dupes)} already in memory · {len(alerts)} strong matches",
        "",
    ]

    lines.append(f"## 🚨 Instant alerts (score ≥ {alert_score})")
    if alerts:
        for ann, s in alerts:
            lines.append(f"- **[{s.score}] {ann.title}** — {ann.source}")
            if ann.url:
                lines.append(f"  {ann.url}")
            lines.append(f"  why: {'; '.join(s.reasons) if s.reasons else '—'}")
    else:
        lines.append("- none this cycle")
    lines.append("")

    lines.append("## All new programs")
    if new_items:
        for ann, s in new_items:
            lines.append(f"- **[{s.score} · {s.grade}] {ann.title}** — {ann.source}")
            if ann.url:
                lines.append(f"  {ann.url}")
            if s.reasons:
                lines.append(f"  + {'; '.join(s.reasons)}")
            for f in s.flags:
                lines.append(f"  ⚠ {f}")
    else:
        lines.append("- nothing new this cycle")
    lines.append("")

    lines.append("## Already in memory (skipped)")
    if dupes:
        for ann, m in dupes:
            lines.append(
                f"- {ann.title} — matched \"{m.matched_title}\" "
                f"({m.kind}, similarity {m.similarity})"
            )
    else:
        lines.append("- none")
    lines.append("")
    return "\n".join(lines)


def alert_lines(new_items: list[tuple[Announcement, ScoreResult]],
                alert_score: int = 70) -> list[str]:
    out = []
    for ann, s in new_items:
        if s.score >= alert_score:
            out.append(f"[{s.score}] {ann.title} — {ann.url}")
    return out
