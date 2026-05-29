# indexnow

Project-agnostic IndexNow client. Submits URLs to all participating search engines (Bing, Yandex, Seznam, Naver, Yep) in parallel, verifies your key file before submitting, and logs results locally.

Stdlib only — Python 3.9+, no install needed.

## One-time setup per domain

1. Generate a key: `openssl rand -hex 16`
2. Deploy as `https://<domain>/<key>.txt` with the key string as its content
   (e.g. `public/<key>.txt` in Next.js)
3. Verify: `curl https://<domain>/<key>.txt` returns the key

## Usage

### Submit a sitemap

```bash
python3 indexnow.py submit \
  --key=<KEY> \
  --sitemap=https://<domain>/sitemap.xml
```

Handles sitemap index files recursively. Auto-batches at 10k URLs (protocol cap).

### Submit specific URLs

```bash
python3 indexnow.py submit \
  --key=<KEY> \
  --urls=https://<domain>/a,https://<domain>/b
```

### Dry run / engine subset

```bash
--dry-run                  # validate, no requests
--engines=bing,yandex      # restrict (debug only)
```

### History

```bash
python3 indexnow.py status                   # last 10, all domains
python3 indexnow.py status --domain=foo.com --verbose --last=20
```

Logs live in `~/.claude/skills/indexnow/history/<domain>.jsonl`.

## Response codes

| Code      | Meaning              | Action                                |
|-----------|----------------------|---------------------------------------|
| 200 / 202 | Accepted             | ok                                    |
| 400       | Bad request          | check JSON / URL format               |
| 403       | Key validation fail  | confirm `<key>.txt` is reachable      |
| 422       | URL/host mismatch    | URLs must be on the keyLocation host  |
| 429       | Rate limited         | wait, resubmit later                  |

Exit 0 if at least one engine accepted the batch; non-zero only if every engine failed.

## Notes

- IndexNow only confirms submission, not indexing. Check actual index status via webmaster tools (Bing/Yandex links printed in `status`).
- Per protocol any one engine forwards to the others, but redundant submission improves coverage and timing — that's why the default hits all five in parallel.
