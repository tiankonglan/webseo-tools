#!/usr/bin/env python3
"""IndexNow submit + status. Stdlib only."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ENGINES = [
    ("bing",   "https://www.bing.com/indexnow"),
    ("yandex", "https://yandex.com/indexnow"),
    ("seznam", "https://search.seznam.cz/indexnow"),
    ("naver",  "https://searchadvisor.naver.com/indexnow"),
    ("yep",    "https://indexnow.yep.com/indexnow"),
]

HISTORY_DIR = Path.home() / ".claude" / "skills" / "indexnow" / "history"
BATCH_SIZE = 10000
SM_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def fetch(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "indexnow-skill/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_sitemap(url: str, _seen: set[str] | None = None) -> list[str]:
    """Recursively parse sitemap or sitemap index. Returns flat URL list."""
    seen = _seen if _seen is not None else set()
    if url in seen:
        return []
    seen.add(url)
    try:
        data = fetch(url)
    except Exception as e:
        print(f"  ⚠️  failed to fetch {url}: {e}", file=sys.stderr)
        return []
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        print(f"  ⚠️  bad XML at {url}: {e}", file=sys.stderr)
        return []

    tag = root.tag.replace(SM_NS, "")
    if tag == "sitemapindex":
        urls = []
        for sm in root.findall(f"{SM_NS}sitemap"):
            loc = sm.find(f"{SM_NS}loc")
            if loc is not None and loc.text:
                urls.extend(parse_sitemap(loc.text.strip(), seen))
        return urls
    if tag == "urlset":
        out = []
        for u in root.findall(f"{SM_NS}url"):
            loc = u.find(f"{SM_NS}loc")
            if loc is not None and loc.text:
                out.append(loc.text.strip())
        return out
    print(f"  ⚠️  unknown sitemap root tag: {tag}", file=sys.stderr)
    return []


def post_indexnow(endpoint_url: str, body: dict, timeout: int = 30) -> tuple[int, str]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        endpoint_url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "indexnow-skill/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        msg = ""
        try:
            msg = e.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        return e.code, msg
    except Exception as e:
        return 0, str(e)[:200]


def submit_to_all(body: dict, engines: list[tuple[str, str]]) -> dict[str, dict]:
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=len(engines)) as ex:
        futs = {ex.submit(post_indexnow, url, body): name for name, url in engines}
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                code, msg = fut.result()
            except Exception as e:
                code, msg = 0, str(e)[:200]
            results[name] = {"status": code, "msg": msg}
    return results


def log_submission(host: str, url_count: int, results: dict, sample: list[str]) -> None:
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "domain": host,
        "url_count": url_count,
        "engines": {k: v["status"] for k, v in results.items()},
        "urls_sample": sample[:5],
    }
    with (HISTORY_DIR / f"{host}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def select_engines(arg: str | None) -> list[tuple[str, str]]:
    if not arg:
        return ENGINES
    want = {e.strip().lower() for e in arg.split(",") if e.strip()}
    chosen = [(n, u) for n, u in ENGINES if n in want]
    if not chosen:
        sys.exit(f"error: no matching engines in --engines={arg}. Available: {[n for n,_ in ENGINES]}")
    return chosen


def fmt_status(code: int) -> str:
    if code in (200, 202):
        return f"✅ {code}"
    if code == 0:
        return "❌ network"
    if code == 429:
        return f"⚠️  {code}"
    return f"❌ {code}"


def cmd_submit(args: argparse.Namespace) -> int:
    if not args.key:
        sys.exit("error: --key is required")
    if not args.sitemap and not args.urls:
        sys.exit("error: must provide --sitemap or --urls")

    if args.urls:
        url_list = [u.strip() for u in args.urls.split(",") if u.strip()]
        if not url_list:
            sys.exit("error: --urls is empty")
    else:
        print(f"fetching sitemap: {args.sitemap}")
        url_list = parse_sitemap(args.sitemap)
        if not url_list:
            sys.exit("error: no URLs found in sitemap")
        print(f"  found {len(url_list)} URLs")

    host = urlparse(url_list[0]).netloc
    if not host:
        sys.exit(f"error: cannot extract host from {url_list[0]}")

    # validate same-host
    mismatched = [u for u in url_list if urlparse(u).netloc != host]
    if mismatched:
        print(f"warning: dropping {len(mismatched)} URLs not on host {host}", file=sys.stderr)
        url_list = [u for u in url_list if urlparse(u).netloc == host]

    key_location = f"https://{host}/{args.key}.txt"
    engines = select_engines(args.engines)

    print(f"\nhost: {host}")
    print(f"key file: {key_location}")
    print(f"engines: {', '.join(n for n,_ in engines)}")
    print(f"urls: {len(url_list)}")

    if not args.dry_run:
        print(f"\nverifying key file...")
        try:
            body = fetch(key_location, timeout=10).decode("utf-8", errors="replace").strip()
        except urllib.error.HTTPError as e:
            sys.exit(f"❌ key file not reachable: HTTP {e.code} at {key_location}\n"
                     f"   Deploy a file containing the key string at that URL (e.g. public/{args.key}.txt), "
                     f"then redeploy. Use --skip-key-check to bypass.")
        except Exception as e:
            sys.exit(f"❌ key file fetch failed: {e}\n   url: {key_location}")
        if body != args.key:
            sys.exit(f"❌ key file content mismatch at {key_location}\n"
                     f"   expected: {args.key}\n   got:      {body[:80]}")
        print("  ✅ key file ok")

    if args.dry_run:
        print("\n[dry-run] no requests sent.")
        print(f"sample: {url_list[:3]}")
        return 0

    # batch (IndexNow caps 10k per request)
    batches = [url_list[i:i + BATCH_SIZE] for i in range(0, len(url_list), BATCH_SIZE)]
    overall: dict[str, list[int]] = {n: [] for n, _ in engines}

    for bi, batch in enumerate(batches, 1):
        if len(batches) > 1:
            print(f"\nbatch {bi}/{len(batches)} ({len(batch)} urls)")
        else:
            print()
        body = {
            "host": host,
            "key": args.key,
            "keyLocation": key_location,
            "urlList": batch,
        }
        results = submit_to_all(body, engines)
        for name, _ in engines:
            r = results.get(name, {"status": 0, "msg": "missing"})
            label = name.ljust(8)
            line = f"  {label}  {fmt_status(r['status'])}"
            if r["msg"] and r["status"] not in (200, 202):
                line += f"  {r['msg']}"
            print(line)
            overall[name].append(r["status"])
        log_submission(host, len(batch), results, batch)

    # exit non-zero if every engine failed
    any_ok = any(any(c in (200, 202) for c in codes) for codes in overall.values())
    return 0 if any_ok else 1


def read_history(domain: str | None) -> list[dict]:
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    files = [HISTORY_DIR / f"{domain}.jsonl"] if domain else sorted(HISTORY_DIR.glob("*.jsonl"))
    entries = []
    for fp in files:
        if not fp.exists():
            continue
        with fp.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    entries.sort(key=lambda e: e.get("ts", ""), reverse=True)
    return entries


def cmd_status(args: argparse.Namespace) -> int:
    entries = read_history(args.domain)
    if not entries:
        scope = f"domain {args.domain}" if args.domain else "any domain"
        print(f"no submission history for {scope}.")
        print(f"(history dir: {HISTORY_DIR})")
        return 0

    if args.domain:
        title = f"Submissions for {args.domain}"
    else:
        domains = sorted({e["domain"] for e in entries})
        title = f"Submissions across {len(domains)} domain(s): {', '.join(domains)}"
    print(title)
    print("=" * len(title))

    limit = args.last if args.last else 10
    print(f"\nLast {min(limit, len(entries))} of {len(entries)} submissions:")
    for e in entries[:limit]:
        eng = e.get("engines", {})
        ok = [k for k, v in eng.items() if v in (200, 202)]
        bad = [f"{k}({v})" for k, v in eng.items() if v not in (200, 202)]
        line = f"  {e['ts']}  {e['domain']}  {e['url_count']:>5} urls  ✅ {' '.join(ok) or '-'}"
        if bad:
            line += f"  ⚠️  {' '.join(bad)}"
        print(line)
        if args.verbose and e.get("urls_sample"):
            for u in e["urls_sample"]:
                print(f"      · {u}")

    # per-engine success rate
    print("\nEngine success rate (all history):")
    engine_stats: dict[str, list[int]] = {}
    for e in entries:
        for k, v in e.get("engines", {}).items():
            engine_stats.setdefault(k, []).append(v)
    for name, _ in ENGINES:
        codes = engine_stats.get(name, [])
        if not codes:
            continue
        ok = sum(1 for c in codes if c in (200, 202))
        pct = ok * 100 // len(codes)
        mark = "  " if pct >= 90 else "← "
        print(f"  {name.ljust(8)} {pct:>3}%  ({ok}/{len(codes)}) {mark}")

    print("\nReal index status (check manually):")
    print("  Bing:   https://www.bing.com/webmasters/indexnow")
    print("  Yandex: https://webmaster.yandex.com/")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="indexnow", description="IndexNow submit + status")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("submit", help="submit URLs to IndexNow")
    sp.add_argument("--key", required=True, help="IndexNow key (must match public/<key>.txt on host)")
    sp.add_argument("--sitemap", help="sitemap URL to pull URLs from")
    sp.add_argument("--urls", help="comma-separated URLs (incremental push)")
    sp.add_argument("--engines", help=f"comma-separated subset of: {','.join(n for n,_ in ENGINES)}")
    sp.add_argument("--dry-run", action="store_true", help="validate and print plan, no requests")
    sp.set_defaults(func=cmd_submit)

    st = sub.add_parser("status", help="show submission history")
    st.add_argument("--domain", help="filter by domain (default: all)")
    st.add_argument("--last", type=int, default=10, help="show last N entries (default 10)")
    st.add_argument("--verbose", action="store_true", help="show URL samples")
    st.set_defaults(func=cmd_status)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
