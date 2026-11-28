"""BountyScout self-checks. Run from the agent/ directory:

    python3 -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bountyscout import embed
from bountyscout.agent import run_once
from bountyscout.config import Config
from bountyscout.memory import LocalMemory
from bountyscout.models import Announcement
from bountyscout.scoring import rules_score
from bountyscout.sources import DATA_DIR, MockSource


class TestEmbed(unittest.TestCase):
    def test_identical_texts_have_cosine_one(self):
        v = embed.embed("orbitlend bug bounty usdc", "orbitlend")
        self.assertAlmostEqual(embed.cosine(v, v), 1.0, places=5)

    def test_unrelated_texts_are_far_apart(self):
        a = embed.embed("orbitlend bug bounty rewards usdc testnet security")
        b = embed.embed("grandma pancake recipe butter flour sugar breakfast")
        self.assertLess(embed.cosine(a, b), 0.5)


class TestMemory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.mem = LocalMemory(Path(self.tmp) / "memory.json", threshold=0.92)
        self.original = Announcement(
            title="OrbitLend launches bug bounty — up to $75,000 in USDC",
            url="https://orbitlend.example/bug-bounty",
            summary=("OrbitLend is opening a bug bounty program with rewards up to "
                     "$75,000 paid in USDC. Report vulnerabilities directly to "
                     "security@orbitlend.example. Testing is on testnet only, "
                     "no submission fee, KYC only at payout."),
        )
        self.mem.remember(self.original)

    def test_exact_repost_is_seen(self):
        m = self.mem.seen(self.original)
        self.assertIsNotNone(m)
        self.assertEqual(m.kind, "exact")

    def test_reworded_repost_is_similar(self):
        repost = Announcement(
            title="OrbitLend launches bug bounty program — up to $75,000 in USDC",
            url="https://web3news.example/orbitlend-bounty",
            summary=("OrbitLend is opening a bug bounty program with rewards up to "
                     "$75,000 paid in USDC. Report vulnerabilities directly to "
                     "security@orbitlend.example. Testing is on testnet only, "
                     "no submission fee, and KYC is only at payout."),
        )
        m = self.mem.seen(repost)
        self.assertIsNotNone(m)
        self.assertEqual(m.kind, "similar")
        self.assertGreaterEqual(m.similarity, 0.92)

    def test_new_program_is_unseen(self):
        fresh = Announcement(
            title="Zephyr Pay opens a bug bounty",
            url="https://zephyrpay.example/bounty",
            summary="Zephyr Pay pays cash for API vulnerabilities. Email us.",
        )
        self.assertIsNone(self.mem.seen(fresh))


class TestScoring(unittest.TestCase):
    def test_direct_free_cash_beats_staked_token_bounty(self):
        strong = Announcement(
            title="Meridian Protocol launches direct bug bounty — up to $250,000",
            summary=("Rewards up to $250,000 in USDC. Submit reports directly to "
                     "security@meridian.example — no submission fee. Testing on "
                     "our public testnet. KYC is only required at payout."),
        )
        weak = Announcement(
            title="NebulaChain bounty: earn $NEB for finding bugs",
            summary=("Rewards are paid in $NEB only. A stake of 250 USDC is "
                     "required per report (stake required)."),
        )
        s, w = rules_score(strong), rules_score(weak)
        self.assertGreaterEqual(s.score, 70)
        self.assertLess(w.score, 45)
        self.assertTrue(any("entry barrier" in f for f in w.flags))
        self.assertTrue(any("security@" in r for r in s.reasons))


class TestEndToEndMock(unittest.TestCase):
    def test_demo_cycle_counts_and_digest(self):
        tmp = tempfile.mkdtemp()
        state = Path(tmp)
        cfg = Config(state_dir=str(state))
        mem = LocalMemory(state / "memory.json", threshold=cfg.dedupe_threshold)
        for raw in json.loads((DATA_DIR / "sample_seen.json").read_text()):
            mem.remember(Announcement.from_dict(raw))
        summary = run_once(cfg, MockSource(), mem, llm=None, state_dir=state)
        feed = json.loads((DATA_DIR / "sample_announcements.json").read_text())
        self.assertEqual(summary["scanned"], len(feed))
        self.assertEqual(summary["new"] + summary["dupes"], len(feed))
        self.assertEqual(summary["dupes"], 2)          # 1 exact + 1 reworded repost
        self.assertGreaterEqual(summary["alerts"], 2)  # Meridian + HarborDEX
        digest = (state / "digests" / "latest.md").read_text()
        self.assertIn("Instant alerts", digest)
        self.assertIn("Meridian Protocol", digest)
        self.assertIn("Already in memory", digest)
        self.assertTrue((state / "alerts.log").exists())


if __name__ == "__main__":
    unittest.main()
