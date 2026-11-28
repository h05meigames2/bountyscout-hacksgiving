# Hacksgiving Google Form — draft answers (BountyScout)

**Project name**
BountyScout

**Short description (one paragraph)**
BountyScout is a personal agent that lives on a Fly.io Sprite and keeps watch for new bug-bounty programs for a solo security researcher. On a schedule it pulls fresh program announcements from web/X sources through the Apify connector, checks every one against its long-term memory in Pinecone — exact reposts and reworded reposts are recognised and skipped — scores genuinely new programs against a personal criteria profile (direct submission channel, free to enter, cash/stablecoin rewards, KYC only at payout, testnet available) with explainable deterministic rules plus an optional LLM assist, and produces a daily digest with instant alerts for strong matches. It runs as a boot-started Sprite service, costs cents per day at minimum size, and needs no API keys on the box: the Sprites gateway attaches connector credentials, while a mock mode with bundled sample data lets anyone run the full loop locally with zero setup.

**Sprites connectors used**
Apify (perception — crawling announcement sources), Pinecone (long-term memory — dedupe / "have I seen this program?"), Ollama (optional — LLM second opinion blended into the deterministic score).

**Code link**
https://github.com/h05meigames2/bountyscout-hacksgiving

**Demo link**
Live Sprite: https://bountyscout-agent-b63yy.sprites.app — BountyScout runs there as a boot-started service, fully live on both connectors (Apify for perception, Pinecone for memory; no API keys on the box). First live cycle (2026-11-28): crawled Immunefi through the Apify connector, scanned 52 real bug-bounty programs, scored all 52 as new, and committed all 52 to its Pinecone long-term memory. Local zero-setup mock demo: https://github.com/h05meigames2/bountyscout-hacksgiving/blob/main/demo/demo-output.txt

**Built during Hacksgiving week (Nov 23–29, 2026)**
Yes — designed, built, tested and demoed locally during the event week, then deployed to the Sprite and switched to live connectors on 2026-11-28 (runbook + deployment record in DEPLOY.md).
