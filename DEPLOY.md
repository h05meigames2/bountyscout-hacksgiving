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
