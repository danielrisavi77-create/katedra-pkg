"""Offline reconciliation of bibliography entries against operator-provided catalogues."""
import argparse
from collections import defaultdict
from difflib import SequenceMatcher
import json
from tempfile import TemporaryDirectory
import time
from pathlib import Path
from discover_books import hints
import re
import unicodedata
from urllib.parse import quote, urlsplit

HOSTS = dict(crossref="doi.org", openalex="openalex.org", openaire="explore.openaire.eu",
             openlibrary="openlibrary.org", dabar="urn.nsk.hr", hrcak="hrcak.srce.hr")


def norm(value):
    text = unicodedata.normalize("NFKD", str(value or "").lower().replace("đ", "d").replace("ı\u0301", "í"))
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c))))


ET_AL = re.compile(r"\s+(?:i\s+(?:dr\.?|drugi|sur\.?)|et\s+al\.?)$", re.I)


def title_key(value):
    """Keep lexical content, including dates, when normalizing typesetting."""
    value = re.sub(r"&amp;", "&", value, flags=re.I)
    value = re.sub(r"</?(?:i|b|em|strong|sup|sub|jats:italic|jats:bold)>", " ", value, flags=re.I)
    value = re.sub(r"\b(?:[A-Z]\.){2,}", lambda m: m[0].replace(".", ""), value)
    value = re.sub(r"\b((?:18|19|20)\d\d)[–—-](\d\d)\b",
                   lambda m: m[1]+"-"+m[1][:2]+m[2] if m[2] > m[1][2:] else m[0], value)
    return norm(value)


def name_lists(cited, n):
    """Handle 'A, Ana, B, Ivo i C, Eva' without reordering people."""
    groups = re.split(r"\s+(?:i|and|&|/)\s+|;", cited.strip())
    chunks = [[x.strip() for x in group.strip().rstrip(",").split(",")] for group in groups]
    if len(groups) == n:
        yield [", ".join(parts) for parts in chunks]
    if sum(map(len, chunks)) == n:
        yield [name for group in chunks for name in group]
    if sum((len(g)+1)//2 for g in chunks) == n and all(len(g) == 1 or len(g)%2 == 0 for g in chunks):
        yield [", ".join(g[i:i+2]) for g in chunks for i in range(0, len(g), 2)]


def person(part, name, full=False):
    family, comma, given = part.partition(",")
    cited = norm(given+" "+family if comma else part).split()
    actual = norm(name).split()
    if min(len(cited), len(actual)) < 2:
        return False
    if not comma and len(cited) == 2 and cited == actual[::-1] and min(map(len, cited)) > 1:
        cited = actual
    if full:
        return cited == actual and len(cited[0]) > 1 and len(cited[-1]) > 1
    if (len(actual) == 2 and min(map(len, actual)) > 1 and len(cited) > 2
            and all(len(w) == 1 for w in cited[1:-1])):
        cited = [cited[0], cited[-1]]
    if len(cited) == 2 and len(actual) == 3 and cited[-1] == actual[-1]:
        actual = [actual[0], actual[-1]]
    return (len(cited) == len(actual) and len(cited[-1]) >= 2 and cited[-1] == actual[-1]
            and all(a == b or (min(len(a), len(b)) == 1 and a[0] == b[0])
                    for a, b in zip(cited, actual)))


def author_score(cited, catalog, distinctive=False):
    names = catalog.split(";")
    if not norm(cited) or not norm(catalog):
        return 0
    if ET_AL.search(cited.strip()):
        lead = ET_AL.sub("", cited.strip()).strip(", ")
        if distinctive and len(names) >= 2 and person(lead, names[0], full=True):
            return 1
    else:
        for parts in name_lists(cited, len(names)):
            if all(person(part, name) for part, name in zip(parts, names)):
                return 1
    first = norm(re.split(r",| i |;| and ", cited)[0]).split()
    if any(len(w) > 2 and w in norm(names[0]).split() for w in first):
        return 0.6
    return 0


def score(s, c):
    title, other = title_key(s["title"]), title_key(c.get("title") or "")
    raw = c.get("raw") or {}
    if c["provider"] == "crossref":
        primary, subs = raw.get("title") or [], raw.get("subtitle") or []
        variants = primary + (raw.get("original-title") or []) + [a+" "+b for a, b in zip(primary, subs)]
        if c.get("title") in primary and any(title == title_key(t) for t in variants):
            other = title
    if not title or not other:
        return
    year = re.fullmatch(r"(\d{4})[a-z]?", s["year"])
    if not year or not re.fullmatch(r"\d{4}", str(c.get("year"))):
        return
    reported = str(c["year"])
    if c["provider"] == "crossref":
        for key in ("published", "issued", "published-print", "published-online"):
            dates = (c["raw"].get(key) or {}).get("date-parts") or []
            if dates and dates[0] and str(dates[0][0]) == year[1]:
                reported = year[1]
                break
    delta = abs(int(year[1])-int(reported))
    if delta > 1:
        return
    distinctive = title == other and len(title) >= 32 and len(title.split()) >= 5
    authors = author_score(s["authors"], c.get("authors") or "", distinctive)
    similarity = SequenceMatcher(None, title[:550], other[:550], autojunk=False).ratio()
    if not authors or similarity < 0.78 or (delta and similarity < 0.94):
        return
    if any("retract" in json.dumps(raw.get(k)).lower() for k in ("relation", "update-to", "updated-by")):
        return
    exact = (title == other and len(title) >= 16 and len(title.split()) >= 3
             and authors == 1 and delta == 0)
    return dict({k: c.get(k) for k in ("title", "authors", "url", "doi", "provider", "checkedAt")}, year=reported,
                exact=exact, titleSimilarity=round(similarity, 4), authorMatch=authors, yearDifference=delta)


def safe(c):
    try:
        u = urlsplit(c["url"])
        if c["provider"] == "openaire" and c.get("doi"):
            return (bool(re.fullmatch(r"10\.\d{4,9}/[-a-z0-9._();/:]+", c["doi"], re.I))
                    and c["url"] == "https://doi.org/"+c["doi"])
        if u.scheme != "https" or u.netloc != HOSTS[c["provider"]] or not u.path.strip("/"):
            return False
    except (ValueError, KeyError, TypeError):
        return False
    if c["provider"] != "crossref":
        return True
    doi = c.get("doi") or ""
    raw = c.get("raw") or {}
    return (bool(re.fullmatch(r"10\.\d{4,9}/[-a-z0-9._();/:]+", doi, re.I))
            and c["url"] == "https://doi.org/"+doi and raw.get("DOI") == doi
            and c.get("title") in (raw.get("title") or []) and bool(c.get("checkedAt")))


def issue_evidence(source, record):
    """Suggest bibliographic corrections only. Page coordinates never approve a DOI."""
    venue = norm((source.get("title") or "") + " " + (source.get("venue") or ""))
    pages = str(record.get("page") or "")
    volume = str(record.get("volume") or "")
    if not re.fullmatch(r"\d{1,5}[-–]\d{1,5}", pages) or not volume.isdigit():
        return None
    for journal in record.get("container-title") or []:
        label = norm(journal)
        if len(label) < 6:
            continue
        coords = re.escape(label) + r" (?:vol )?" + volume + r"(?: \d+){0,2} " + norm(pages)
        if re.search(r"(?:^| )"+coords+r"(?: |$)", venue):
            return dict(journal=journal, volume=volume, pages=pages)
    return None


class Catalog:
    def __init__(self, catalogs):
        self.by_id = defaultdict(list)
        self.by_title = defaultdict(list)
        self.registry = {}
        for file in catalogs:
            for c in json.loads(file.read_text(encoding="utf-8")):
                if not safe(c):
                    continue
                if "work" in c or "id" in c:
                    self.by_id[c.get("work"), c.get("id")].append(c)
                elif c["provider"] in ("hrcak", "dabar"):
                    self.by_title[norm(c["title"])].append(c)
                if c["provider"] == "crossref":
                    key = "https://api.crossref.org/works/" + quote(c["doi"], safe="!'()*").lower()
                    self.registry[key] = dict(checkedAt=c["checkedAt"], body=dict(message=c["raw"]))

    def search(self, work, src):
        fields = {k: str(src.get(k) or "") for k in ("authors", "title", "year")}
        row = dict(fields, work=work, id=src["id"], candidates=[], status="incomplete")
        if not all(fields.values()):
            return dict(row, reason="missing_metadata")
        matches = {}
        for c in self.by_id[work, src["id"]] + self.by_title[norm(fields["title"])]:
            hit = score(fields, c)
            if hit:
                coords = issue_evidence(src, c.get("raw") or {})
                if coords:
                    hit["issueEvidence"] = coords
                key = (hit["doi"] or hit["url"]).lower()
                rank = (hit["exact"], hit["provider"] == "crossref", hit["titleSimilarity"],
                        hit["authorMatch"], -hit["yearDifference"])
                if key not in matches or rank > matches[key][0]:
                    matches[key] = rank, hit
        hits = [h for _, h in sorted(matches.values(), key=lambda p:p[0], reverse=True)]
        exact = [h for h in hits if h["exact"]]
        status = "review" if hits else "not_found"
        # A work-level Open Library record has no edition DOI. Retain it
        # as a lead, not as evidence for or against the edition identifier.
        competing = [h for h in exact if h["provider"] != "openlibrary" or h["doi"]]
        if len(competing) == 1 and competing[0]["provider"] == "crossref":
            return dict(row, candidates=hits, status="matched")
        if len(exact) > 1:
            status, reason = "ambiguous", "multiple_identities"
        elif exact:
            reason = "registry_required"
        elif not hits:
            reason = "no_eligible_candidate"
        elif hits[0]["yearDifference"]:
            reason = "year_mismatch"
        elif hits[0]["authorMatch"] < 1:
            reason = "author_mismatch"
        elif hits[0]["titleSimilarity"] < 1:
            reason = "title_mismatch"
        else:
            reason = "insufficient_title"
        return dict(row, candidates=hits, status=status, reason=reason)


def run(directory, files, out, baseline=None):
    cat = Catalog(files)
    registry = json.loads(baseline.read_text(encoding="utf-8")) if baseline else {}
    rows = []
    for path in sorted(directory.glob("*.json")):
        seen = set()
        manuscript = json.loads(path.read_text(encoding="utf-8"))
        recovered = hints(manuscript)
        for src in manuscript["sources"]:
            if not src.get("id") or src["id"] in seen:
                raise ValueError(f"Missing or duplicate source ID in {path.name}")
            seen.add(src["id"])
            if any(src.get(k) for k in ("urlOrDoi", "url", "doi")):
                continue
            row = cat.search(path.name, src)
            if src["id"] in recovered:
                hint = recovered[src["id"]]
                row["hint"] = hint
                row["candidates"] = cat.search(path.name, {**src, **hint})["candidates"]
                if row["candidates"]:
                    row.update(status="review", reason="reconstructed_metadata")
            rows.append(row)
            for hit in row["candidates"]:
                if hit["provider"] == "crossref":
                    key = "https://api.crossref.org/works/" + quote(hit["doi"], safe="!'()*").lower()
                    registry.setdefault(key, cat.registry[key])
    out.mkdir(parents=True, exist_ok=False)
    for name, value in (("discovery", rows), ("registry", registry)):
        (out / (name+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    return rows


def collect(directory, cache):
    # One sequential client per service. No network calls from the offline matcher.
    from concurrent.futures import ThreadPoolExecutor
    import discover_books
    import discover_crossref
    import discover_openalex
    cache.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = [pool.submit(discover_crossref.run, directory, cache),
                 pool.submit(discover_books.run, directory, cache)]
        for provider in ("openaire", "openalex"):
            tasks.append(pool.submit(discover_openalex.discover, directory, cache, provider))
        for task in tasks:
            task.result()
    return [cache / (k+".json") for k in ("crossref", "books", "openaire", "openalex")]


def public_catalogs(directory, catalogs, cache):
    """Corroborate only eligible DOI leads, respecting a provider-wide pause."""
    from corroborate_doi import corroborate
    files = [*catalogs, *collect(directory, cache)]
    extra = cache / "extra-crossref.json"
    pause = cache / "crossref-cache" / "retry-after.json"
    if not pause.exists() or json.loads(pause.read_text(encoding="utf-8"))["until"] <= time.time():
        with TemporaryDirectory() as tmp:
            rows = run(directory, files, Path(tmp) / "first-pass")
            corroborate(rows, json.loads((cache / "crossref.json").read_text(encoding="utf-8")),
                        cache / "doi-cache", extra)
    if extra.exists():
        files.append(extra)
    return files


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("catalog", nargs="*", type=Path)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--public-cache", type=Path, help="Opt in to public metadata searches and cache results here")
    args = p.parse_args()
    if args.public_cache:
        args.catalog = public_catalogs(args.directory, args.catalog, args.public_cache)
    if not args.catalog:
        p.error("Supply catalogue files or --public-cache DIR")
    run(args.directory, args.catalog, args.out, args.baseline)
