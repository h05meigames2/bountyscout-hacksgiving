# DEPLOY.md — BountyScout on a real Fly.io Sprite

Ordered runbook for when the Fly.io account exists. Nothing here has been
run yet — deployment waits on the account owner completing §1–§3.
Research basis: `../research-sprites.md` (official Fly/Sprites docs,
crawled 2026-11-28).

## 0. What a Sprite is (one paragraph)

A Sprite is a persistent, hardware-isolated (Firecracker) Linux VM with an
ext4 disk that survives pauses. It bills per second while running and is
free while paused (warm pause keeps process state, wake 100–500 ms; cold
drops memory, wake 1–2 s). Long-lived processes are registered as
**services** inside the Sprite — they start at boot and restart on crash.
CLI: `sprite`. REST API: `https://api.sprites.dev/v1/…`.

## 1. Owner steps — account (user only, ~5 min)

1. Sign up at <https://fly.io> (Free plan: $1 one-time credit, no card,
   expires in 7 days; adding a card gives $5/mo usage + $30 Sprites credit
   for new Free orgs).
2. ⚠ Free-plan gotcha: exceeding the $5 usage converts the org to
   Pay-As-You-Go and bills the whole month. BountyScout at minimum size
   costs ≈ $0.40 for 48 h always-on (cents with pause-between-cycles), so
   this is not a practical risk — but don't leave other things running.

## 2. Owner steps — connectors (user only, dashboard)

Dashboard → org → **Connectors** → Add connection, once per provider, using
the owner's own provider accounts/keys (credentials are stored encrypted in
the org, are never returned by the API, and never land on the Sprite):

- **Apify** — perception (crawls the announcement sources).
- **Pinecone** — memory. Create the index once from the Pinecone console or
  direct API (index *delete* is blocked through the connector by design):
  name `bountyscout-memory`, dimension **384**, metric **cosine**.
- **Ollama** (optional) — scoring assist.

For each connection, set the **Access Configuration** to allow the name
prefix `bountyscout-` (access is deny-by-default; the Sprite in §4 is named
`bountyscout`, and prefix grants keep any future Sprite locked out).

## 3. Owner steps — hand over deploy access (Sprites API token)

The Free plan allows **1 member**, so access is shared via an org-scoped
**Sprites API token** — this is the intended mechanism:

1. Go to <https://sprites.dev/account> → create a token for the org.
2. Hand the token over through a secure channel (never plain chat/email).
   The token grants the full Sprites API for that org (create / destroy /
   exec / files / checkpoints / services / connector management) — treat it
   as root for Sprites in that org. It can never reveal stored connector
   credentials.
3. After the event, rotate it (generate a fresh token / re-authenticate).

On the operator side, the token is consumed browser-free (the documented
CI path):

```bash
curl -fsSL https://sprites.dev/install.sh | sh     # installs the `sprite` CLI
sprite auth setup --token "<org/token-id/secret>"  # or export SPRITES_TOKEN=…
sprite list                                        # sanity check: org visible
```

## 4. Create the Sprite and get the code in

```bash
sprite create bountyscout        # name matters: connector prefix grant in §2
sprite use bountyscout
# Option A — git (repo must be pushed first):
sprite exec -- git clone <repo-url> ~/bountyscout
# Option B — no git remote: use the Filesystem API / SSHFS (see research §1).
sprite exec -- bash -lc "cd ~/bountyscout/agent && pip install -r requirements.txt"
```

## 5. Discover connector gateway URLs (from inside the Sprite)

Connector calls only work from inside a running Sprite — the gateway
identifies the Sprite by request signature; there is **no key to set**:

```bash
sprite exec -- curl -s https://api.sprites.dev/v1/gateway/list
# → note the connection_id for apify, pinecone (and ollama if added)
```

Gateway base URLs are then:

- `https://api.sprites.dev/v1/gateway/apify/<connection_id>`
- `https://api.sprites.dev/v1/gateway/pinecone/<connection_id>`
- `https://api.sprites.dev/v1/gateway/ollama/<connection_id>/v1` (LLM, optional)

## 6. Register BountyScout as a service

Services start at boot and restart on crash/cold boot — this is what keeps
the agent alive on a Sprite (it does not prevent pausing; a paused Sprite
wakes on the next inbound call, and the poll loop simply resumes):

```bash
sprite exec -- sprite-env services create bountyscout \
  --cmd python3 --args "-m,bountyscout" \
  --dir ~/bountyscout/agent \
  --env "APIFY_BASE_URL=https://api.sprites.dev/v1/gateway/apify/<connection_id>" \
  --env "APIFY_ACTOR_ID=apify/website-content-crawler" \
  --env "BOUNTYSCOUT_SOURCES=<comma-separated announcement page URLs>" \
  --env "PINECONE_API_BASE_URL=https://api.sprites.dev/v1/gateway/pinecone/<connection_id>" \
  --env "PINECONE_INDEX=bountyscout-memory" \
  --env "BOUNTYSCOUT_STATE_DIR=/home/sprite/bountyscout/agent/state"
# optional LLM assist:
#   --env "LLM_BASE_URL=https://api.sprites.dev/v1/gateway/ollama/<connection_id>/v1"
#   --env "LLM_MODEL=kimi-k3"
```

No `APIFY_TOKEN` / `PINECONE_API_KEY` is set — in gateway mode the client
deliberately sends no key; the gateway attaches the stored credential.

## 7. Verify it is alive (in order)

```bash
sprite info bountyscout                                   # state / size
sprite exec -- sprite-env services list                   # bountyscout: running
sprite exec -- tail -50 /.sprite/logs/services/bountyscout.log
sprite exec -- bash -lc "cd ~/bountyscout/agent && \
  APIFY_BASE_URL=… PINECONE_API_BASE_URL=… python3 -m bountyscout --once"   # one forced cycle
sprite exec -- cat ~/bountyscout/agent/state/digests/latest.md             # digest exists
sprite exec -- cat ~/bountyscout/agent/state/alerts.log                    # alerts (if any ≥70)
sprite checkpoint create                                  # snapshot the working setup
```

Expected first-cycle log line:
`[bountyscout] source=apify memory=pinecone llm=off interval=3600s`
(`llm=on` when the Ollama env is set; `memory=local-json` means Pinecone
was unreachable and the agent fell back — check the gateway URL/prefix.)

## 8. Rollback / teardown

```bash
sprite exec -- sprite-env services delete bountyscout     # stop the agent
sprite restore <checkpoint-id>                            # roll back disk state
sprite destroy bountyscout                                # remove entirely
```

And rotate the §3 token at <https://sprites.dev/account> when the event is
over.

## Cost expectation

Minimum Sprite (0.0625 vCPU / 256 MB) ≈ $0.0038/h compute + storage
$0.50/GB/mo → **≈ $0.40 worst case for 48 h always-on**, a few cents if it
pauses between cycles. Comfortably inside the $1 no-card credit; the $30
Sprites credit (with card) covers weeks of judging-period runtime.

## DEPLOYED — 2026-11-28 (08:01–08:07 UTC)

- **Sprite:** `bountyscout-agent` in org `h05mei-games2-gmail-com`
  (Personal). The name differs from §4's `bountyscout` because the deploy
  token is scoped to sprite names with prefix `bountyscout-` — creating
  `bountyscout` with it is rejected ("sprite name must start with
  'bountyscout-'"). URL: https://bountyscout-agent-b63yy.sprites.app
- **Code:** cloned from the public repo into `/home/sprite/bountyscout`
  (repo root = this `agent/` folder, so the service dir is
  `/home/sprite/bountyscout`, not `~/bountyscout/agent` as §6 assumed);
  `requests` was already present in the Sprite's pyenv Python 3.13.17.
- **Service:** `bountyscout` — running since 2026-11-28T08:06:45Z.
  Command is the **absolute** interpreter path
  `/.sprite/languages/python/pyenv/versions/3.13.17/bin/python3 -m bountyscout`
  (a bare `python3` in the service context resolves to an interpreter
  without `requests` and crash-loops). Only env set:
  `BOUNTYSCOUT_STATE_DIR=/home/sprite/bountyscout/state`.
- **Mode: FALLBACK (mock source + local JSON memory) — live connectors
  NOT active.** From inside the Sprite,
  `curl -s https://api.sprites.dev/v1/gateway/list` returns
  `"connections": []`, so no Apify/Pinecone connection IDs exist for this
  Sprite and no gateway base URLs could be configured. The deploy token
  cannot inspect or fix this (`GET /v1/oauth/connections` →
  `403 {"error":"full-access token required"}`). **Fix (dashboard /
  full-access side):** confirm the Apify and Pinecone connections exist
  in the org and that each connection's Access Configuration grants
  prefix `bountyscout-` (an exact-name grant for `bountyscout` can never
  match — that name cannot be created under the token scope). After the
  fix, re-run §5 to get the connection IDs and recreate the service with
  the §6 gateway env vars; no other change is needed.
- **Smoke test (fallback, on-Sprite):** `python3 -m bountyscout --demo`
  reproduced the canonical result — scanned 8 · new 6 · dupes 2 ·
  alerts 2. The service's own first cycle wrote
  `state/digests/digest-2026-11-28-080646.md` (+ `latest.md`),
  4 alert lines in `state/alerts.log`, and `state/memory.json`.
  Note: the service's Python stdout is block-buffered, so the
  `[bountyscout] source=mock …` startup line flushes to the log later;
  the state files are the immediate proof of a cycle.
- **Checkpoint:** v2 (2026-11-28 08:07 UTC) — restore with
  `sprite restore v2`.
- **Reading the agent's output:**
  - Logs: `sprite exec -s bountyscout-agent -- tail -50 /.sprite/logs/services/bountyscout.log`
  - Latest digest: `sprite exec -s bountyscout-agent -- cat ~/bountyscout/state/digests/latest.md`
  - Alerts: `sprite exec -s bountyscout-agent -- cat ~/bountyscout/state/alerts.log`
  - Service status: `sprite exec -s bountyscout-agent -- sprite-env services list`

## LIVE CUTOVER — 2026-11-28 (08:11–09:00 UTC)

The §2 access grants landed and the agent is now **fully live**
(`source=apify`, `memory=pinecone` — verified by building the runtime
in-Sprite and by the cycle outputs below).

- **Gateway discovery (from inside the Sprite):**
  `curl -s https://api.sprites.dev/v1/gateway/list` now returns both
  connections, each with `access_policy.name_prefix = "bountyscout-"`:
  - Apify — id `RMLa3Hhv2HcLfSiqb5GrHg`, base
    `https://api.sprites.dev/v1/gateway/apify/RMLa3Hhv2HcLfSiqb5GrHg`
  - Pinecone — id `SUYqA7Fmiv124RsHDDztQg`, base
    `https://api.sprites.dev/v1/gateway/pinecone/SUYqA7Fmiv124RsHDDztQg`
- **Service:** `bountyscout` recreated 08:20 UTC (final form after the
  restart at 08:25:18 UTC, pid 658) with the §6 env vars, same absolute
  pyenv interpreter, dir `/home/sprite/bountyscout`. Two gotchas found:
  1. `sprite-env services create --env` takes ONE comma-separated
     `KEY=val,...` list — repeated `--env` flags silently overwrite
     each other (only the last survives).
  2. Because of (1), `BOUNTYSCOUT_SOURCES` can hold only ONE URL in the
     service env (a comma would corrupt the env list). It is set to
     `https://immunefi.com/explore/`.
  Full env: `APIFY_BASE_URL`, `APIFY_ACTOR_ID=apify/website-content-crawler`,
  `BOUNTYSCOUT_SOURCES`, `PINECONE_API_BASE_URL`, `PINECONE_INDEX=bountyscout-memory`,
  `PINECONE_INDEX_HOST`, `BOUNTYSCOUT_STATE_DIR=/home/sprite/bountyscout/state`.
- **`PINECONE_INDEX_HOST` is required in gateway mode:** `memory.py`
  otherwise resolves the index's direct data-plane host and calls it
  with no key (401). Set it to the gateway path
  `…/gateway/pinecone/<id>/indexes/bountyscout-memory` so fetch/query/
  upsert/describe all ride the gateway (round-trip probe verified:
  upsert → fetch → query → delete → stats, all HTTP 200).
- **Pinecone index fix:** the index created during setup had an
  integrated-embedding **document schema** (NVIDIA llama-text-embed-v2),
  which rejects the classic vectors API — fetch/query/upsert all
  returned HTTP 400 ("reads/writes must go through the documents API").
  The index was empty, so it was deleted and recreated via the direct
  Pinecone API as a plain dense index (384 dim, cosine, serverless
  AWS us-east-1, same name and host). The agent needs no code change.
- **Apify connector endpoint allowlist:** `run-sync-get-dataset-items`
  is NOT supported by the connector — both `/v2/acts/…` and
  `/v2/actors/…` spellings return `403 {"error":"endpoint is not
  supported by the Apify connector"}`, as does the actor-runs LIST
  endpoint. The documented async flow works: `POST /v2/actors/<actor>/runs`
  → poll `GET /v2/actor-runs/<id>` → `GET /v2/datasets/<id>/items`.
  `bountyscout/sources.py` was patched accordingly (async flow, 900 s
  poll deadline) in both the repo copy and the Sprite (identical file,
  md5 `afb9c94a6d3dd63134a69ca916785787`; 7 local unit tests pass).
  Push the patch to GitHub so the public repo matches the deployment.
- **Live smoke test — first real cycle (service boot cycle, started
  08:25:18 UTC):**
  - Apify crawl of immunefi.com/explore: ~11 min, 79 raw dataset items
    (a parallel probe run of the same input took 10 m 41 s and yielded
    the same 79).
  - Digest `state/digests/digest-2026-11-28-084020.md`:
    **Scanned 52 · 52 new · 0 already in memory · 0 strong matches**
    (top score 54 — Immunefi platform programs score mid-range by
    design; alert threshold is 70, so `alerts.log` was unchanged).
    Every item is tagged source `apify` with real program URLs/prizes.
  - Memory commit: all **52 vectors** landed in Pinecone namespace
    `bountyscout` (verified via the list API: 52 ids, ~09:00 UTC).
    seen()-reads (fetch+query per item) ran against Pinecone
    throughout the cycle.
  - Full cycle wall time ≈ 35–40 min at observed gateway speeds
    (crawl ~11 min + per-item gateway reads/writes); the 3600 s poll
    interval starts after each cycle, so cycles cannot overlap.
  - Cosmetic note: for Immunefi `/information/` pages the crawler item
    has no top-level title, so titles fall back to the first line of
    extracted text ("Log in"); scoring/URLs/prizes are unaffected.
- **Checkpoint:** v3 (2026-11-28 09:00 UTC) — the verified live
  configuration. Restore with `sprite restore v3`.
