"""BountyScout CLI.

  python -m bountyscout            # daemon loop (poll on the configured interval)
  python -m bountyscout --once     # a single real cycle, then exit
  python -m bountyscout --demo     # full loop on bundled sample data, zero setup
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from .agent import build_runtime, run_forever, run_once
from .config import Config
from .models import Announcement
from .sources import DATA_DIR


def _demo(cfg: Config) -> None:
    """Deterministic demo: fresh state, memory pre-seeded with programs the
    agent 'saw last week', then one cycle over the sample feed — which contains
    an exact repost and a reworded repost of a seeded program, so dedupe shows
    up in the digest alongside the new finds."""
    state_dir = Path(cfg.state_dir) / "demo-state"
    if state_dir.exists():
        shutil.rmtree(state_dir)
    state_dir.mkdir(parents=True)

    demo_cfg = Config(**{**cfg.__dict__, "state_dir": str(state_dir)})
    source, memory, _ = build_runtime(demo_cfg, mock=True)

    seen_items = json.loads((DATA_DIR / "sample_seen.json").read_text())
    for raw in seen_items:
        memory.remember(Announcement.from_dict(raw))
    print(f"[demo] memory pre-seeded with {memory.count()} programs from last week\n")

    summary = run_once(demo_cfg, source, memory, llm=None, state_dir=state_dir)
    print(f"[demo] cycle summary: {summary}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="bountyscout", description=__doc__)
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    parser.add_argument("--demo", action="store_true", help="run the bundled sample-data demo")
    args = parser.parse_args()

    cfg = Config.from_env()
    if args.demo:
        _demo(cfg)
    elif args.once:
        source, memory, llm = build_runtime(cfg)
        summary = run_once(cfg, source, memory, llm)
        print(f"[bountyscout] cycle summary: {summary}")
    else:
        run_forever(cfg)


if __name__ == "__main__":
    main()
