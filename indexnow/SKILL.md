---
name: indexnow
description: Submit URLs to IndexNow (Bing/Yandex/Seznam/Naver/Yep) for instant search engine indexing. Project-agnostic — only needs a key + sitemap URL. Use when the user asks to "submit to indexnow", "ping search engines", "push sitemap to bing/yandex", or wants to notify search engines after publishing content.
---

# IndexNow Skill

Project-agnostic IndexNow client. Submits URLs to all participating search engines in parallel, logs results locally, and reports per-engine success rate over time.

## When to use

- User wants to notify search engines after publishing new content
- User says "submit to IndexNow", "ping Bing/Yandex", "push the sitemap"
- User asks "did we submit X recently?" / "show indexnow history"

## Prerequisites (one-time, user does this)

These are NOT done by the skill — the user has to set this up on each domain once:

1. Generate a key: `openssl rand -hex 16` → e.g. `a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6`
2. Deploy as `https://<domain>/<key>.txt` with the key string as its content (e.g. `public/<key>.txt` in a Next.js project)
3. Verify: `curl https://<domain>/<key>.txt` should return the key

The skill assumes this is already done. If the user hasn't done it, walk them through these 3 steps first.

## How to invoke

The skill is a single Python script (stdlib only, no install). Run it via:

```bash
python3 ~/.claude/skills/indexnow/indexnow.py <subcommand> [args]
```

### Submit from sitemap (full push)

```bash
python3 ~/.claude/skills/indexnow/indexnow.py submit \
  --key=<KEY> \
  --sitemap=https://<domain>/sitemap.xml
```

Handles sitemap index files (recursively follows nested `<sitemap><loc>`). Batches automatically at 10,000 URLs per request (IndexNow protocol cap).

### Submit specific URLs (incremental push)

```bash
python3 ~/.claude/skills/indexnow/indexnow.py submit \
  --key=<KEY> \
  --urls=https://<domain>/blog/post-a,https://<domain>/zh/blog/post-a
```

For multi-language sites, include both locale variants.

### Dry run

Add `--dry-run` to validate without sending requests. Useful for confirming the host extraction and key file path before the real call.

### Limit engines (debug only)

```bash
--engines=bing,yandex
```

Default is all five engines in parallel. Don't restrict unless debugging — the protocol auto-propagates but redundant submission improves coverage and timing.

### Status / history

```bash
# all domains, last 10 submissions
python3 ~/.claude/skills/indexnow/indexnow.py status

# specific domain
python3 ~/.claude/skills/indexnow/indexnow.py status --domain=ailandscape.garden

# with URL samples
python3 ~/.claude/skills/indexnow/indexnow.py status --domain=ailandscape.garden --verbose --last=20
```

Shows: timestamp, URL count, per-engine status code, per-engine success rate over all history. Logs live in `~/.claude/skills/indexnow/history/<domain>.jsonl`.

## Engines submitted to

Hard-coded list (parallel POST):

- `bing` — https://www.bing.com/indexnow
- `yandex` — https://yandex.com/indexnow
- `seznam` — https://search.seznam.cz/indexnow
- `naver` — https://searchadvisor.naver.com/indexnow
- `yep` — https://indexnow.yep.com/indexnow

Per protocol any one engine forwards to the others, but redundant submission is more reliable than relying on transitive propagation.

## Response codes

| Code      | Meaning              | Action                                |
|-----------|----------------------|---------------------------------------|
| 200 / 202 | Accepted             | ok                                    |
| 400       | Bad request          | check JSON / URL format               |
| 403       | Key validation fail  | confirm `<key>.txt` is reachable      |
| 422       | URL/host mismatch    | URLs must be on the keyLocation host  |
| 429       | Rate limited         | wait, resubmit later                  |

Failures on one engine do not affect others. The CLI exits 0 if at least one engine succeeded for the batch, non-zero only if every engine failed.

## Real indexing status

IndexNow only confirms submission, not indexing. To check actual indexing, the user has to log into webmaster tools — the `status` output prints these URLs:

- Bing: https://www.bing.com/webmasters/indexnow
- Yandex: https://webmaster.yandex.com/

The skill does not scrape these (would need per-site auth).

## Design notes

- **Project-agnostic**: never reads or writes project files. Only needs domain + key as args.
- **Stdlib only**: no `pip install`, no `npm install`. Works anywhere Python 3.9+ is available.
- **Local-only history**: JSONL append-only at `~/.claude/skills/indexnow/history/`. Not synced across machines — that's intentional, IndexNow is fire-and-forget and doesn't need strong consistency.
- **No log rotation**: history grows forever (few MB/year is fine).
