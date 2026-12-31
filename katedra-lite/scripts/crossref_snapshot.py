"""Opt-in Crossref lookup for public bibliographies. No manuscript body or arbitrary URL requests."""

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import time
import unicodedata
import urllib.parse
import urllib.request

API = "https://api.crossref.org/works"
FIELDS = "DOI title original-title subtitle author published issued published-online published-print updated-by update-to relation container-title volume issue page".split()


def normal(s):
    return " ".join(
        re.findall(
            r"[^\W_]+",
            "".join(
                c
                for c in unicodedata.normalize("NFKD", s.lower())
                if not unicodedata.combining(c)
            ),
        )
    )


def exact(s, m):
    title = normal(s["title"])
    listed = [normal(x) for x in m.get("title", [])]
    if len(title) < 15 or title not in listed or m.get("subtitle"):
        return False
    year = str(s["year"])[:4]
    years = {
        str(row[0])
        for field in ("issued", "published", "published-print", "published-online")
        for row in (m.get(field) or {}).get("date-parts", [])
        if row
    }
    names = [a.get("family", "") for a in m.get("author", [])]
    authors = set(normal(s["authors"]).split()) - {"i", "and", "et", "al"}
    found = set(
        normal(
            " ".join(
                str(a.get(k) or "")
                for a in m.get("author", [])
                for k in ("given", "family")
            )
        ).split()
    )
    return bool(
        year in years
        and names
        and authors
        and authors <= found
        and all(name and set(normal(name).split()) <= authors for name in names)
    )


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read(url):
    if not url.startswith((API + "/", API + "?")):
        raise ValueError("unexpected registry endpoint")
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Katedra-Bibliography/1.0"}
        )
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=12) as res:
            data = res.read(1500001)
            if len(data) <= 1500000:
                return json.loads(data)["message"]
    except (OSError, ValueError, KeyError) as err:
        if getattr(err, "code", 0) in (403, 418, 429):
            raise RuntimeError(
                "Crossref unavailable. Stop and retain previously saved records."
            ) from err
    finally:
        time.sleep(1.05)
    return None


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    tmp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}


def collect(folder, out, search=False):
    out.mkdir(exist_ok=True, parents=True)
    records = load(out / "crossref.json")
    cache = load(out / "queries.json")
    linked = out / "linked"
    linked.mkdir(exist_ok=True)
    items = [(p, load(p)) for p in sorted(folder.glob("*.json"))]
    # Process explicit identifiers first, then search strictly matching records.
    for discovery in [False, True] if search else [False]:
        for p, ms in items:
            for s in ms["sources"]:
                locator = s.get("doi") or s.get("urlOrDoi") or s.get("url") or ""
                doi = re.sub(
                    r"^(?:https?://(?:dx\.)?doi.org/|doi:\s*)", "", locator, flags=re.I
                ).lower()
                if discovery:
                    if (
                        locator
                        or not all(s.get(k) for k in ("authors", "title", "year"))
                        or len(s["title"]) < 15
                    ):
                        continue
                    q = " ".join(
                        (s["title"][:195], s["authors"][:80], str(s["year"])[:4])
                    )
                    key = hashlib.sha256(q.encode()).hexdigest()
                    if key not in cache:
                        result = read(
                            API
                            + "?"
                            + urllib.parse.urlencode(
                                {"query.bibliographic": q, "rows": 3}
                            )
                        )
                        if not result:
                            continue
                        matches = {
                            m["DOI"].lower()
                            for m in result.get("items", [])
                            if m.get("DOI") and exact(s, m)
                        }
                        cache[key] = next(iter(matches)) if len(matches) == 1 else ""
                        write(out / "queries.json", cache)
                    doi = cache[key]
                if not re.fullmatch(r"10\.\d{4,9}/[^\s]{1,190}", doi):
                    continue
                url = API + "/" + urllib.parse.quote(doi, safe="!'()*")
                if url.lower() not in records:
                    m = read(url)
                    if not m or str(m.get("DOI", "")).lower() != doi:
                        continue
                    records[url.lower()] = dict(
                        checkedAt=datetime.datetime.now(
                            datetime.timezone.utc
                        ).isoformat(),
                        body=dict(message={k: m[k] for k in FIELDS if k in m}),
                    )
                    write(out / "crossref.json", records)
                if discovery and exact(s, records[url.lower()]["body"]["message"]):
                    s.update(
                        doi=doi,
                        urlOrDoi="https://doi.org/" + doi,
                        doiOrigin="crossref_search",
                    )
            write(linked / p.name, ms)
            print(
                p.name,
                "discovery",
                discovery,
                "records",
                len(records),
                "queries",
                len(cache),
                flush=True,
            )
    write(out / "crossref.json", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--search-public-references", action="store_true")
    args = parser.parse_args()
    collect(args.folder, args.out, args.search_public_references)
