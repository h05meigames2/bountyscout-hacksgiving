# BountyScout

A personal agent that lives on a **Fly.io Sprite** and keeps watch for new
bug-bounty programs — so a solo security researcher never has to refresh
announcement pages again.

Every poll cycle it runs a real agent loop:

1. **Perceive** — pull fresh program announcements from configured web/X
   sources through the **Apify** Sprites connector.
2. **Remember** — check each announcement against long-term memory in
   **Pinecone**: exact reposts and reworded reposts are recognised and
   skipped; only genuinely new programs move on.
3. **Judge** — score each new program against a criteria profile: direct
   submission channel (own `security@` email) over third-party platforms,
   free to enter (no deposit / stake / submission fee), cash or stablecoin
   rewards over project tokens, KYC only at payout, testnet available.
   Scoring is deterministic rules with written reasons; an optional LLM
   (any OpenAI-compatible endpoint, e.g. the **Ollama** connector) can
   blend in at 30% weight — the demo never depends on it.
4. **Report** — write a daily digest (`state/digests/`), append strong
   matches (score ≥ 70) to `state/alerts.log`, and only then commit the
   new programs to memory (a crash mid-cycle re-processes, never loses,
   a find).

Built for [Fly.io Hacksgiving 2026](https://fly.io/hacksgiving).

## Connectors used (and why)

| Connector | Role in BountyScout |
|---|---|
| **Apify** | Perception. Runs Actors / saved tasks that crawl the configured announcement pages and X sources, returns dataset items. |
| **Pinecone** | Long-term memory. Stores one vector per program ever seen; dedupe = exact-id fetch, then a similarity query (cosine ≥ 0.92 = same program). |
| **Ollama** (optional) | Judgment assist. OpenAI-compatible chat endpoint used only to blend a second opinion into the rules score. |

On a Sprite, none of these keys ever touch the box: the agent calls the
Sprites gateway (`https://api.sprites.dev/v1/gateway/<provider>/<connection_id>/…`)
with **no Authorization header** — the gateway identifies the Sprite by
request signature and attaches the stored credential. Off-Sprite (local
development), the same code calls the providers directly with personal API
keys from the environment. With **no keys at all**, BountyScout runs in
**mock mode** on bundled sample data, so the full loop and demo work
anywhere with zero setup.

Embeddings are a deterministic local hashed bag-of-words (384-dim, title
tokens double-weighted), so dedupe behaves identically in mock, local, and
Pinecone modes. Pinecone stores those same vectors; its hosted inference
can replace the embedder later without changing the memory interface.

## Quick start (no keys, no account)

```bash
cd agent
pip install -r requirements.txt        # only dependency: requests
./demo/demo.sh                         # full loop on sample data → demo/demo-output.txt
python3 -m unittest discover -s tests -v
```

Demo result on the bundled data: memory pre-seeded with 2 programs, feed of
8 announcements → **6 new, 2 already in memory (1 exact repost at similarity
1.0, 1 reworded repost at 0.978), 2 strong matches** (Meridian Protocol 90,
HarborDEX 80), 2 worth a look, 2 weak with explicit barrier flags
(stake-required token bounty; upfront-KYC token bounty).

## Running it

```bash
python3 -m bountyscout            # daemon: poll every BOUNTYSCOUT_POLL_SECONDS
python3 -m bountyscout --once     # one cycle, then exit
python3 -m bountyscout --demo     # bundled sample-data demo (fresh state)
```

State lives in `BOUNTYSCOUT_STATE_DIR` (default `./state`): `memory.json`
(local memory fallback), `digests/` (one file per cycle + `latest.md`),
`alerts.log`.

### Real mode (direct provider keys, e.g. on your laptop)

```bash
export APIFY_TOKEN=...                 # enables the Apify source
export APIFY_ACTOR_ID=apify/website-content-crawler
export BOUNTYSCOUT_SOURCES=https://example.org/bounties,https://example.net/security
export PINECONE_API_KEY=...            # enables Pinecone memory
export PINECONE_INDEX=bountyscout-memory
python3 -m bountyscout --once
```

If Pinecone is unreachable or unconfigured, memory falls back to the local
JSON store automatically — the agent never stops watching because its
memory backend is down.

### On a Sprite (production)

See **DEPLOY.md** for the full ordered runbook. In short: create the Sprite,
clone this repo inside it, point the base URLs at the Sprites gateway
(connection ids discovered from inside via `GET /v1/gateway/list`), and
register the agent as a Sprite **service** so it starts at boot and restarts
on crash:

```bash
sprite create bountyscout
sprite use bountyscout
sprite exec -- git clone <this-repo> ~/bountyscout   # or your exec/console flow
# inside the Sprite:
cd ~/bountyscout/agent && pip install -r requirements.txt
sprite-env services create bountyscout \
  --cmd python3 --args "-m,bountyscout" --dir ~/bountyscout/agent \
  --env "APIFY_BASE_URL=https://api.sprites.dev/v1/gateway/apify/<connection_id>" \
  --env "PINECONE_API_BASE_URL=https://api.sprites.dev/v1/gateway/pinecone/<connection_id>"
```

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `BOUNTYSCOUT_STATE_DIR` | `./state` | Digests, alerts, local memory |
| `BOUNTYSCOUT_POLL_SECONDS` | `3600` | Daemon poll interval |
| `BOUNTYSCOUT_DEDUPE_THRESHOLD` | `0.92` | Cosine ≥ this = same program |
| `BOUNTYSCOUT_ALERT_SCORE` | `70` | Score ≥ this = instant alert |
| `APIFY_TOKEN` | — | Direct-mode Apify key (never set on a Sprite) |
| `APIFY_BASE_URL` | `https://api.apify.com` | Direct API or Sprites gateway URL |
| `APIFY_ACTOR_ID` | `apify/website-content-crawler` | Actor run per cycle |
| `BOUNTYSCOUT_SOURCES` | — | Comma-separated URLs fed to the Actor as startUrls |
| `PINECONE_API_KEY` | — | Direct-mode Pinecone key (never set on a Sprite) |
| `PINECONE_API_BASE_URL` | — | Sprites gateway URL for Pinecone |
| `PINECONE_INDEX` | `bountyscout-memory` | Index name |
| `PINECONE_INDEX_HOST` | — | Data-plane host (skips control-plane lookup) |
| `PINECONE_NAMESPACE` | `bountyscout` | Vector namespace |
| `LLM_BASE_URL` | — | Any OpenAI-compatible base (e.g. Ollama gateway `/v1`) |
| `LLM_API_KEY` | — | Optional; omitted automatically in gateway mode |
| `LLM_MODEL` | `llama3.1` | Model for the optional scoring assist |

## Why Python

Sprites ship Python preinstalled, the workload is I/O-bound polling (no
build step, no native deps), and the whole agent is stdlib + `requests` —
it starts fast after a cold wake and is trivial to audit. The connector
abstraction is three small classes (`sources.py`, `memory.py`, `llm.py`)
behind env-var configuration, so swapping a provider or adding one is a
~50-line change.

## Layout

```
bountyscout/
  models.py     Announcement + canonical ids
  embed.py      deterministic local embeddings + cosine
  config.py     env-driven configuration
  sources.py    MockSource + ApifySource (connector: perception)
  memory.py     LocalMemory + PineconeMemory (connector: memory)
  scoring.py    deterministic criteria scorer (+ negation guards)
  llm.py        optional OpenAI-compatible scoring assist (Ollama connector)
  digest.py     digest + alert rendering
  agent.py      the loop: perceive → remember → judge → report
  __main__.py   CLI: daemon / --once / --demo
  data/         sample feed + pre-seeded memory for the demo
tests/          unittest suite (7 tests) + captured output
demo/           demo.sh + captured demo-output.txt
submission/     Hacksgiving form answers + social post drafts
DEPLOY.md       step-by-step Sprite deployment runbook
```
