"""The agent loop: perceive → remember → judge → report.

One cycle:
  1. PERCEIVE  — pull fresh announcements from the source (Apify in production,
                 mock data in the demo).
  2. REMEMBER  — ask long-term memory about each one; exact and near-duplicate
                 matches are skipped, everything else is new.
  3. JUDGE     — score each new program against the criteria profile
                 (deterministic rules, optional LLM assist).
  4. REPORT    — write the digest (state/digests/), append instant alerts for
                 strong matches (state/alerts.log), print the digest, and only
                 then commit the new programs to memory.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from .config import Config
from .digest import alert_lines, render_digest
from .llm import build_llm
from .memory import build_memory
from .scoring import score_announcement
from .sources import ApifySource, MockSource


def _now() -> datetime:
    return datetime.now(timezone.utc)


def run_once(cfg: Config, source, memory, llm=None, state_dir: Path | None = None) -> dict:
    state_dir = Path(state_dir or cfg.state_dir)
    (state_dir / "digests").mkdir(parents=True, exist_ok=True)

    items = [a for a in source.fetch() if a.title]
    new_items, dupes = [], []
    for ann in items:
        match = memory.seen(ann)
        if match is not None:
            dupes.append((ann, match))
        else:
            result = score_announcement(ann, llm=llm, alert_score=cfg.alert_score)
            new_items.append((ann, result))

    date_str = _now().strftime("%Y-%m-%d")
    digest = render_digest(date_str, new_items, dupes, scanned=len(items),
                           alert_score=cfg.alert_score)
    stamp = _now().strftime("%Y-%m-%d-%H%M%S")
    (state_dir / "digests" / f"digest-{stamp}.md").write_text(digest)
    (state_dir / "digests" / "latest.md").write_text(digest)

    alerts = alert_lines(new_items, alert_score=cfg.alert_score)
    if alerts:
        with open(state_dir / "alerts.log", "a") as fh:
            for line in alerts:
                fh.write(f"{_now().isoformat()}  {line}\n")

    # Commit to memory last: a crash mid-cycle re-processes, never loses, a find.
    for ann, result in new_items:
        memory.remember(ann, score=result.score)

    print(digest)
    return {
        "scanned": len(items),
        "new": len(new_items),
        "dupes": len(dupes),
        "alerts": len(alerts),
        "memory_size": memory.count() if hasattr(memory, "count") else None,
    }


def build_runtime(cfg: Config, mock: bool = False):
    """Wire the components for a mode. Mock mode = sample data + local memory."""
    state_dir = Path(cfg.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    if mock:
        source = MockSource()
        memory = build_memory(cfg, state_dir, force_local=True)
    else:
        source = ApifySource(cfg) if cfg.apify_configured else MockSource()
        memory = build_memory(cfg, state_dir)
    return source, memory, build_llm(cfg)


def run_forever(cfg: Config) -> None:
    source, memory, llm = build_runtime(cfg)
    print(f"[bountyscout] source={source.name} memory={memory.name} "
          f"llm={'on' if llm else 'off'} interval={cfg.poll_interval_seconds}s")
    while True:
        try:
            summary = run_once(cfg, source, memory, llm)
            print(f"[bountyscout] cycle done: {summary}")
        except Exception as exc:  # the loop must survive a bad cycle
            print(f"[bountyscout] cycle failed: {exc}")
        time.sleep(cfg.poll_interval_seconds)
