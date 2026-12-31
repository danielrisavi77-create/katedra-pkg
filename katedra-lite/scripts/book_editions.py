"""Look up Open Library editions for previously selected work IDs, with a resumable cache."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import hashlib
import time
from urllib.request import build_opener, Request
from urllib.error import HTTPError
from crossref_snapshot import NoRedirect
from discover_crossref import delay, save


def collect(rows, cache, include_review=False):
    keys = sorted({h["url"] for r in rows if include_review or r.get("reason")=="registry_required"
                   for h in r["candidates"] if h["provider"]=="openlibrary" and (include_review or h.get("exact"))
                   and re.fullmatch(r"https://openlibrary\.org/works/OL[1-9]\d*W", h["url"])})
    cache.mkdir(exist_ok=True, parents=True)
    pause = cache/"limits.json"
    until = json.loads(pause.read_text(encoding="utf-8"))["until"] if pause.exists() else 0
    data = {}
    stopped = time.time() < until
    for url in keys:
        dest = cache/(hashlib.sha256(url.encode()).hexdigest()+".json")
        if not dest.exists() and not stopped:
            time.sleep(1.1)
            req = Request(url+"/editions.json?limit=100", headers={"User-Agent":"Katedra-Lite/1.0"})
            try:
                with build_opener(NoRedirect()).open(req, timeout=16) as res:
                    result = json.loads(res.read(4000000))
                if isinstance(result.get("entries"),list):
                    save(dest, dict(result,checkedAt=datetime.now(timezone.utc).isoformat()))
            except HTTPError as err:
                if err.code in (401,403,429,503):
                    stopped = True
                    until = time.time() + delay(err.headers.get("Retry-After") if err.headers else None)
                    save(pause,dict(until=until))
            except (OSError,ValueError):
                continue
        if dest.exists():
            data[url]=json.loads(dest.read_text(encoding="utf-8"))
    save(cache/"editions.json",data)
    return data


def edition_link(row, venue, editions):
    from catalog_links import author_list, title_key
    if row.get("reason")!="registry_required" or len(row["candidates"])!=1:
        return
    hit=row["candidates"][0]
    if hit["provider"]!="openlibrary" or not hit["exact"] or hit.get("doi"):
        return
    cited=author_list(row["authors"])
    if not cited or cited!=author_list(hit["authors"]) or title_key(row["title"])!=title_key(hit["title"]):
        return
    work=hit["url"]
    data=editions.get(work)
    if not data or data.get("size")!=len(data.get("entries",[])):
        return

    def normalized(value):
        return " ".join(re.findall(r"[^\W_]+",title_key(value)))

    matches=[]
    for item in data["entries"]:
        if (item.get("works")!=[{"key":work.removeprefix("https://openlibrary.org")}]
                or title_key(item.get("title",""))!=title_key(row["title"])
                or re.findall(r"\b\d{4}\b",item.get("publish_date",""))!=[row["year"]]
                or not re.fullmatch(r"/books/OL[1-9]\d*M",item.get("key",""))):
            continue
        for publisher in item.get("publishers",[]):
            label=normalized(publisher).removeprefix("naklada ")
            if len(label)>=6 and " "+label+" " in " "+normalized(venue)+" ":
                matches.append((item["key"],publisher))
                break
    if len(matches)==1:
        key,publisher=matches[0]
        return dict(work=row["work"],id=row["id"],title=row["title"],authors=row["authors"],
                    year=row["year"],url="https://openlibrary.org"+key,provider="openlibrary",
                    workUrl=work,venue=venue,publisher=publisher,checkedAt=data["checkedAt"],
                    catalogTitle=hit["title"],catalogYear=hit["year"],catalogAuthors=hit["authors"])


def timestamp(value):
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except (ValueError, TypeError):
        return False


def publisher_match(label, venue):
    from catalog_links import title_key
    publisher = title_key(label).strip('. "„“”«»')
    # Avoid accepting a nested imprint (e.g. "University Press" within
    # "Another University Press"). Use only complete publisher fields.
    return len(publisher) >= 6 and publisher in {
        title_key(field).strip('. "„“”«»') for field in re.split(r"[:,;]", venue)
    }


REVIEW_ACTIONS = {
    "not_pending": "Zasebna provjera izvora već je u tijeku ili zapis više nije aktualan.",
    "missing_fields": "Dopuniti naslov, godinu i mjesto objave iz izvornog popisa literature.",
    "no_book_candidates": "Nema kandidata među dostavljenim zapisima Open Library.",
    "incomplete_edition_lists": "Nedostaje potpun popis izdanja barem jednog mogućeg djela. Provjeriti ISBN.",
    "work_title_mismatch": "Provjeriti naslov i podnaslov djela na naslovnici.",
    "edition_title_mismatch": "Naslov izdanja razlikuje se od navoda. Usporediti puni naslov i podnaslov.",
    "publisher_mismatch": "Usporediti naziv nakladnika i oznaku nakladničke kuće s impresumom.",
    "year_mismatch": "Godina izdanja ne odgovara navodu. Provjeriti godinu konkretnog pretiska.",
    "multiple_editions": "Više izdanja odgovara godini i nakladniku. Razlučiti ih ISBN-om ili oznakom izdanja.",
    "author_mismatch": "Provjeriti puna imena, uloge i redoslijed autora prema naslovnici.",
    "work_year_conflict": "Godina zapisa djela proturječi godini izdanja. Provjeriti godinu i ISBN.",
    "unique_edition": "Jedno izdanje odgovara naslovu, autorima, nakladniku i godini. To nije provjera sadržaja.",
}


def book_result(row, hits, editions):
    """Check all potentially competing work records against their edition lists."""
    from catalog_links import author_list, title_key
    src = row["original"]
    title = title_key(src["title"])
    names = author_list(src["authors"])
    report = dict(work=row["work"], id=row["id"], original=src, suggestions=[])

    def review(reason):
        report["reason"] = reason
        return None, report

    if row.get("status") != "review" or row.get("reason") in ("existing", "stale"):
        return review("not_pending")
    if not title or not re.fullmatch(r"[12]\d{3}", src["year"]) or not src["venue"].strip():
        return review("missing_fields")
    if not hits:
        return review("no_book_candidates")
    incomplete = False
    comparable = False
    possible = []
    for hit in hits:
        work = hit.get("url", "")
        primary = title_key(hit.get("title", ""))
        if not primary or not (primary == title or title.startswith(primary+":") or primary.startswith(title+":")):
            continue
        comparable = True
        if (hit.get("provider") != "openlibrary" or hit.get("doi") or not timestamp(hit.get("checkedAt"))
                or not re.fullmatch(r"https://openlibrary\.org/works/OL[1-9][0-9]*W", work)):
            incomplete = True
            continue
        data = editions.get(work, {})
        items = data.get("entries")
        if (not isinstance(items, list) or not items or data.get("size") != len(items)
                or not timestamp(data.get("checkedAt"))):
            incomplete = True
            continue
        for item in items:
            key = item.get("key", "")
            if (item.get("works") != [{"key": work.removeprefix("https://openlibrary.org")}]
                    or not re.fullmatch(r"/books/OL[1-9][0-9]*M", key)):
                incomplete = True
                continue
            main = item.get("title", "")
            full = main + (": "+item["subtitle"] if item.get("subtitle") else "")
            actual = main if title_key(main) == title else full
            if title_key(actual) != title or primary not in (title_key(main), title_key(full)):
                continue
            dates = re.findall(r"\b\d{4}\b", item.get("publish_date", ""))
            publishers = item.get("publishers") or []
            year_ok = dates == [src["year"]]
            publisher = next((p for p in publishers if publisher_match(p, src["venue"])), "")
            name_ok = bool(names and names == author_list(hit.get("authors")))
            entry = dict(workUrl=work, url="https://openlibrary.org"+key, catalogTitle=actual,
                         catalogAuthors=hit.get("authors", ""), publicationDate=item.get("publish_date", ""),
                         publishers=publishers, yearMatch=year_ok, publisherMatch=bool(publisher),
                         authorMatch=name_ok, checkedAt=data["checkedAt"],
                         edition=item.get("edition_name", ""), isbn13=item.get("isbn_13", []),
                         isbn10=item.get("isbn_10", []))
            report["suggestions"].append(entry)
            if year_ok and publisher:
                possible.append((hit, entry, publisher))
    report["suggestions"].sort(key=lambda s: (s["yearMatch"], s["publisherMatch"], s["authorMatch"]), reverse=True)
    report["candidateEditions"] = len(report["suggestions"])
    report["suggestions"] = report["suggestions"][:5]
    if incomplete:
        return review("incomplete_edition_lists")
    if not comparable:
        return review("work_title_mismatch")
    if len(possible) > 1:
        return review("multiple_editions")
    if not possible:
        if not report["suggestions"]:
            return review("edition_title_mismatch")
        return review("publisher_mismatch" if report["suggestions"][0]["yearMatch"] else "year_mismatch")
    hit, edition, publisher = possible[0]
    if not edition["authorMatch"]:
        return review("author_mismatch")
    if hit.get("year") != src["year"]:
        return review("work_year_conflict")
    report["reason"] = "unique_edition"
    link = dict(work=row["work"], id=row["id"], original=src, url=edition["url"], provider="openlibrary",
                publisher=publisher, checkedAt=edition["checkedAt"], workUrl=edition["workUrl"],
                catalogTitle=edition["catalogTitle"], catalogAuthors=edition["catalogAuthors"],
                catalogYear=src["year"])
    return link, report


def reconcile_books(rows, catalog, cache, out, offline=False):
    from collections import defaultdict
    keys = {(r["work"], r["id"]) for r in rows}
    if len(keys) != len(rows):
        raise ValueError("Duplicate reference keys")
    grouped = defaultdict(list)
    for hit in catalog:
        key = hit["work"], hit["id"]
        if key in keys and hit.get("provider") == "openlibrary":
            grouped[key].append(hit)
    if offline:
        data = json.loads((cache / "editions.json").read_text(encoding="utf-8"))
    else:
        data = collect([{"candidates": hits} for hits in grouped.values()], cache, include_review=True)
    links, report = [], []
    for row in rows:
        key = row["work"], row["id"]
        hits = grouped[key]
        link, review = book_result(row, hits, data)
        review["action"] = REVIEW_ACTIONS[review["reason"]]
        review["workCandidates"] = [
            {field: hit.get(field) for field in ("title", "authors", "year", "url")}
            for hit in hits if re.fullmatch(r"https://openlibrary\.org/works/OL[1-9][0-9]*W", hit.get("url", ""))
        ]
        if link:
            links.append(link)
        report.append(review)
    out.parent.mkdir(parents=True, exist_ok=True)
    save(out, links)
    save(out.with_name(out.stem+"-review.json"), report)
    return links


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("discovery", type=Path, help="Discovery rows or, with --catalog, unresolved repair records")
    p.add_argument("cache", type=Path)
    p.add_argument("--catalog", type=Path, help="Open Library candidate array from discover_books.py")
    p.add_argument("--out", type=Path, help="Proven edition links (separate from the input catalogue)")
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    rows = json.loads(args.discovery.read_text(encoding="utf-8"))
    if args.catalog or args.out or args.offline:
        if not args.catalog or not args.out or args.catalog.resolve() == args.out.resolve():
            p.error("Supply --catalog and a separate --out")
        print(len(reconcile_books(rows, json.loads(args.catalog.read_text(encoding="utf-8")), args.cache, args.out, args.offline)))
    else:
        collect(rows, args.cache)
