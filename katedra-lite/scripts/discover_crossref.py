"""Opt-in search for *public* bibliography entries. Candidates are never verified sources.

python3 scripts/discover_crossref.py MANUSCRIPT_DIRECTORY OUTPUT_DIRECTORY
Only titles, authors and publication years are submitted. Resume with the same
command. Successful searches (including empty results) are cached by query.
"""
import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from http.client import HTTPException
from itertools import zip_longest
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

API = "https://api.crossref.org/works"
LIMIT = 8 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def query(source):
    title = " ".join(str(source.get("title") or "").split())
    author = " ".join(str(source.get("authors") or "").split())
    year = re.fullmatch(r"([12]\d{3})[a-z]?", str(source.get("year") or "").strip(), re.I)
    if not title or not year:
        return None
    params = {"query.title": title[:350], "query.bibliographic": year[1], "rows": 3}
    if author:
        params["query.author"] = author[:180]
    return API + "?" + urlencode(params)


def jobs(folder):
    # Interleave the manuscripts so a rate-limit pause does not favor long lists.
    groups = []
    for path in sorted(folder.glob("*.json")):
        groups.append([(path.name, s) for s in read(path)["sources"]
                       if not any(str(s.get(k) or "").strip() for k in ("urlOrDoi", "url", "doi"))])
    for batch in zip_longest(*groups):
        yield from filter(None, batch)


def candidate(item, checked, work, sid):
    doi = item.get("DOI") if isinstance(item, dict) else None
    if not isinstance(doi, str) or not re.fullmatch(r"10\.\d{4,9}/\S+", doi, re.I):
        return None
    authors = []
    for author in item.get("author") or []:
        if not isinstance(author, dict):
            continue
        name = " ".join(author[k] for k in ("given", "family") if author.get(k))
        if name or author.get("name"):
            authors.append(name or author["name"])
    year = ""
    for field in ("published", "issued", "published-print", "published-online"):
        dates = (item.get(field) or {}).get("date-parts", [])
        if dates and dates[0] and dates[0][0]:
            year = str(dates[0][0])
            break
    return dict(title=(item.get("title") or [""])[0], authors="; ".join(authors),
                year=year, url="https://doi.org/" + doi, doi=doi, provider="crossref",
                checkedAt=checked, raw=item, work=work, id=sid)


def fetch(opener, url):
    req = Request(url, headers={"User-Agent": "Katedra-Lite/1.0 (public bibliography discovery)",
                                "Accept": "application/json"})
    with opener.open(req, timeout=16) as response:
        payload = response.read(LIMIT + 1)
        if response.status != 200 or len(payload) > LIMIT:
            raise ValueError("unexpected status or oversized response")
        data = json.loads(payload)
        items = data["message"]["items"]
        if data.get("status") != "ok" or not isinstance(items, list):
            raise ValueError("invalid Crossref response")
        return {"checkedAt": now(), "items": items[:3]}


def delay(value):
    try:
        return max(120, int(value))
    except (TypeError, ValueError):
        try:
            return max(120, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return 120


def run(folder, out, offline=False):
    cache = out / "crossref-cache"
    cache.mkdir(parents=True, exist_ok=True)
    pause = cache / "retry-after.json"
    throttle = read(pause) if pause.exists() else {}
    until = throttle.get("until", 0)
    interval = throttle.get("interval", 2.3 if throttle else 1.15)
    stopped = until > time.time()
    log_path = out / "crossref-log.json"
    previous = {}
    if log_path.exists():
        for old in read(log_path):
            errors = old.get("errors", [])
            if old["status"] == "failed":
                errors.append({k: old[k] for k in ("checkedAt", "reason", "retryAfter") if k in old})
            previous[old["work"], old["id"], old.get("queryHash")] = errors
    opener = build_opener(NoRedirect())
    results, log, failures = [], [], {}
    next_call = 0
    consecutive = 0
    pending = list(jobs(folder))

    def publish():
        save(out / "crossref.json", results)
        save(log_path, log)
        print(f"{len(log)}/{len(pending)} sources, {len(results)} candidates", flush=True)

    fetched = 0
    try:
        for work, source in pending:
            if fetched == 25:
                publish()
                fetched = 0
            url = query(source)
            event = dict(work=work, id=source["id"], checkedAt=now())
            log.append(event)
            if not url:
                event.update(status="missing_title_or_year")
                continue
            key = sha256(url.encode()).hexdigest()
            event["queryHash"] = key
            errors = previous.get((work, source["id"], key))
            if errors:
                event["errors"] = errors
            path = cache / (key + ".json")
            if path.exists():
                entry = read(path)
                event["status"] = "cached"
            elif key in failures:
                event.update(status="duplicate_failure", reason=failures[key])
                continue
            elif offline or stopped:
                event.update(status="offline" if offline else "deferred", retryAfter=until)
                continue
            else:
                time.sleep(max(0, next_call - time.monotonic()))
                next_call = time.monotonic() + interval
                event["checkedAt"] = now()
                try:
                    entry = fetch(opener, url)
                except (URLError, HTTPException, OSError, ValueError, KeyError, TypeError) as exc:
                    code = exc.code if isinstance(exc, HTTPError) else None
                    event.update(status="failed", reason=code or type(exc).__name__)
                    failures[key] = event["reason"]
                    consecutive += 1
                    if code in (401, 403, 429, 503) or consecutive >= 5:
                        until = time.time() + delay(exc.headers.get("Retry-After") if code else None)
                        stopped = True
                        save(pause, {"until": until, "reason": event["reason"],
                                     "interval": min(30, 2 * interval)})
                        event["retryAfter"] = until
                    continue
                save(path, entry)
                fetched += 1
                consecutive = 0
                event["status"] = "fetched"
            hits = [candidate(i, entry["checkedAt"], work, source["id"]) for i in entry["items"]]
            event.update(checkedAt=entry["checkedAt"], count=sum(bool(c) for c in hits))
            results.extend(filter(None, hits))
    finally:
        publish()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--offline", action="store_true")
    args = cli.parse_args()
    run(args.folder, args.out, args.offline)
