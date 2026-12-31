"""Opt-in Open Library work search. Work-level years are leads, never proof of edition."""
import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


def hints(manuscript):
    """Recover search terms only when a raw bibliography maps one-to-one to IDs."""
    sources = manuscript["sources"]
    sections = [x for x in manuscript.get("sections", []) if x.get("role") == "literatura"]
    lines = sections[0]["text"].split("\n\n") if len(sections) == 1 else []
    if len(lines) != len(sources):
        return {}
    result = {}
    for i, (s, line) in enumerate(zip(sources, lines)):
        if s.get("authors") or any(s.get(k) for k in ("urlOrDoi", "doi", "url")):
            continue
        if not re.search(r"\b(?:19|20)\d\d\.?\s*$", line) and i+1 < len(lines):
            nxt = sources[i+1]
            if not any(nxt.get(k) for k in ("authors", "urlOrDoi", "doi", "url")):
                line += " " + lines[i+1]
        m = re.fullmatch(r"([^,:\d]{4,60})(?::| -)\s+([^,]{12,240}),.{3,150}\b((?:19|20)\d\d)\.?\s*", line)
        if not m:
            continue
        author = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", m[1].strip())
        if len(author.split()) >= 2:
            result[s["id"]] = dict(authors=author, title=m[2].strip(), year=m[3])
    return result


def query(source):
    title = source.get("title") or ""
    author = re.split(r",|;| i | and | & ", source.get("authors") or "")[0].strip()
    if not title or not author or not source.get("year"):
        return None
    return "https://openlibrary.org/search.json?" + urlencode(dict(
        title=title.split(":")[0][:180], author=author[:80], limit=4,
        fields="key,title,author_name,first_publish_year,publish_year"))


def candidates(data, source):
    for d in data["docs"]:
        if not re.fullmatch(r"/works/OL[0-9]+W", d.get("key", "")):
            continue
        year = str(source["year"])[:4]
        years = list(map(str, d.get("publish_year", [])))
        yield dict(provider="openlibrary", title=d.get("title", ""),
                   authors="; ".join(d.get("author_name", [])),
                   year=year if year in years else str(d.get("first_publish_year", "")),
                   url="https://openlibrary.org"+d["key"], doi="", checkedAt=data["checkedAt"],
                   work=source["work"], id=source["id"])


def run(directory, out):
    out.mkdir(exist_ok=True, parents=True)
    cache = out / "book-cache"
    cache.mkdir(exist_ok=True)
    sources = []
    for path in sorted(directory.glob("*.json")):
        manuscript = json.loads(path.read_text(encoding="utf-8"))
        recovered = hints(manuscript)
        for src in manuscript["sources"]:
            s = {**src, **recovered.get(src["id"], {})}
            if not any(s.get(k) for k in ("urlOrDoi", "url", "doi")) and query(s):
                sources.append(dict(s, work=path.name))
    results, log = [], []
    def publish():
        for name, obj in (("books", results), ("books-log", log)):
            tmp = out / (name+".tmp")
            tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
            tmp.replace(out / (name+".json"))

    last = -10
    pause = cache / "limits.json"
    until = json.loads(pause.read_text(encoding="utf-8"))["until"] if pause.exists() else 0
    for s in sorted(sources, key=lambda x: bool(re.search(r"\d+\s*\(\d+\)|\d+[-–]\d+", x.get("venue") or ""))):
        url = query(s)
        dest = cache / (hashlib.sha256(url.encode()).hexdigest()+".json")
        status = "ok"
        try:
            if not dest.exists():
                if until > time.time():
                    log.append(dict(work=s["work"], id=s["id"], status="deferred", retryAfter=until))
                    continue
                time.sleep(max(0, last + 1.05 - time.monotonic()))
                last = time.monotonic()
                with urlopen(Request(url, headers={"User-Agent":"KatedraBibliography/1.0"}), timeout=20) as r:
                    data = json.load(r)
                data["checkedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                tmp = dest.with_suffix(".tmp")
                tmp.write_text(json.dumps(data), encoding="utf-8")
                tmp.replace(dest)
            results.extend(candidates(json.loads(dest.read_text(encoding="utf-8")), s))
        except (URLError, TimeoutError, ValueError, KeyError) as e:
            status = str(e.code) if isinstance(e, HTTPError) else "error"
            if status in ("429", "403", "503"):
                from discover_crossref import delay
                until = time.time() + delay(e.headers.get("Retry-After") if e.headers else None)
                pause.write_text(json.dumps({"until": until}), encoding="utf-8")
        log.append(dict(work=s["work"], id=s["id"], status=status))
        if len(log) % 25 == 0:
            publish()
    publish()


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
