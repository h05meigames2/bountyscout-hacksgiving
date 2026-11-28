#!/usr/bin/env bash
# BountyScout demo — runs the full agent loop (perceive → remember → judge →
# report) on bundled sample data. No API keys, no network, no setup.
# Output is captured to demo/demo-output.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m bountyscout --demo | tee demo/demo-output.txt
