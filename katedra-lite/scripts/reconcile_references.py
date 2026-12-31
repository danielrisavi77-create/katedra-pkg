"""Offline proposals for unresolved references. Repairs require unique registry evidence.

python3 reconcile_references.py MANUSCRIPTS DISCOVERY REGISTRY OUTPUT [--selection CSV]
The optional semicolon-delimited review export selects unlinked rows. Only its
work and source keys are used. The bibliography and registry supply the evidence.
"""
import argparse
from collections import defaultdict
import csv
from datetime import datetime
import json
from pathlib import Path
import re
from urllib.parse import quote

from literature_discovery import norm

FIELDS = ("authors", "title", "year", "venue")
DOI = re.compile(r"10\.\d{4,9}/[-a-z0-9._();/:]+", re.I)
TAIL = re.compile(r"^(.+?)\s+([1-9]\d{0,3})(?:\s*\((\d+(?:-\d+)?)\))?\s*[:,]\s*(\d+-\d+)\.?$")
REASONS = {
    "unique_chapter": "Poglavlje potvrđuju autor, naslov knjige, stranice, godina i nakladnik.",
    "unique_locator": "Članak potvrđuju naslov, prvi autor, časopis, godište, godina i oznaka članka ili stranice.",
    "unique_report": "Broj izvještaja odgovara DOI-ju i adresi u registru uz naslov, autora, godinu i nakladnički niz.",
    "unique_book": "Jedinstveni DOI knjige potvrđuju naslov, autor, nakladnik i godina zapisa s ISBN-om.",
    "unique_journal": "Jedinstveni DOI potvrđuju časopis, svezak, raspon stranica, godina, naslov i prvi autor.",
    "no_coordinates": "Izvor nema potpun svezak i raspon stranica. Provjeriti izdanje ili potražiti izvorni članak.",
    "no_journal": "Nema podudarnog časopisa, sveska i stranica u registru. Provjeriti bibliografske podatke.",
    "conflicting_dois": "Pronađeno je više mogućih DOI-ja. Usporediti izdanja.",
    "issue_conflict": "Broj časopisa ne podudara se s registrom.",
    "year_conflict": "Godina nije potvrđena datumom objave u registru.",
    "title_conflict": "Razlika u naslovu nije ograničena na prijelom teksta ili manju pogrešku.",
    "author_conflict": "Prvi autor ili popis autora nije dovoljno potvrđen za ispravak.",
    "untrusted_record": "Podaci registra su nepotpuni, povučeni ili nisu vezani uz navedeni DOI.",
    "stale": "Metapodaci otkrića razlikuju se od sadašnjeg rukopisa.",
    "existing": "Zapis već ima poveznicu. Zadržati izvorni unos.",
}


def plain(text):
    return " ".join(str(text or "").replace("&amp;", "&").split())


def words(text):
    return norm(plain(text).replace("&", " and "))


def hyphens(text):
    return re.sub(r"\s*[-–—]\s*", "-", plain(text))


def coordinates(source):
    text = hyphens(source["title"]+" "+source["venue"])
    match = TAIL.fullmatch(text) if len(text) <= 1500 else None
    if not match:
        return None
    head, volume, issue, pages = match.groups()
    start, end = pages.split("-")
    if len(start) > 8 or len(end) > 8 or int(start) >= int(end):
        return None
    return words(head), volume, issue, pages


def near(a, b, limit):
    """Bounded edit distance. Never use fuzzy comparison on publication coordinates."""
    if abs(len(a)-len(b)) > limit:
        return False
    prev = list(range(len(b)+1))
    for i, x in enumerate(a, 1):
        curr = [i]
        for j, y in enumerate(b, 1):
            curr.append(min(prev[j]+1, curr[-1]+1, prev[j-1]+int(x != y)))
        if min(curr) > limit:
            return False
        prev = curr
    return prev[-1] <= limit


def author_ok(text, authors, exact_title):
    if not authors or any(not plain(a.get("given")) or not plain(a.get("family")) for a in authors):
        return False
    lead = re.split(r"\s+(?:i|and|&|et)\s+|;", text)[0]
    fields = lead.split(",")
    if len(fields) < 2:
        return False
    surname, given = words(fields[0]), words(fields[1])
    family, first = words(authors[0]["family"]), words(authors[0]["given"])
    if not surname or not given or not first or not family:
        return False
    if len(authors) == 1 and (re.search(r"\s+(?:i|and|&|et)\s+|;", text) or len(fields) > 2):
        return False
    if given+" "+surname == first+" "+family:
        return True
    if exact_title and surname == family and sorted(given.split()) == sorted(first.split()):
        return True
    if surname != family and not (exact_title and family.endswith(" "+surname) and len(surname) >= 5
                                   and len(given) >= 3 and first.startswith(given+" ")):
        return False
    a, b = given.split()[0], first.split()[0]
    return a == b or (exact_title and a[0] == b[0] and (
        min(len(a), len(b)) == 1 or (min(len(a), len(b)) >= 4 and near(a, b, 2))))


def index_registry(registry):
    index = defaultdict(list)
    for key, record in registry.items():
        m = record.get("body", {}).get("message") or {}
        if m.get("DOI"):
            index[None].append((key, record, m))
        if m.get("type") == "journal-article" and m.get("volume") and m.get("page"):
            index[str(m["volume"]), hyphens(m["page"])].append((key, record, m))
    return index


def registry_error(src, key, record, m):
    doi = m.get("DOI") or ""
    try:
        datetime.fromisoformat(record["checkedAt"])
    except (ValueError, KeyError, TypeError):
        return "untrusted_record"
    if (not DOI.fullmatch(doi) or key != "https://api.crossref.org/works/"+quote(doi, safe="!'()*").lower()
            or any("retract" in json.dumps(m.get(k)).lower() for k in ("relation", "update-to", "updated-by"))):
        return "untrusted_record"
    year = re.fullmatch(r"(\d{4})[a-z]?", src["year"])
    if not year or not any(parts and parts[0] and parts[0][0] == int(year[1])
                           for k in ("published", "issued", "published-online", "published-print")
                           if (parts := (m.get(k) or {}).get("date-parts"))):
        return "year_conflict"


def special_rule(src, m):
    """Additional routes require exact text and type-specific independent anchors."""
    main = plain((m.get("title") or [""])[0])
    subtitle = plain((m.get("subtitle") or [""])[0])
    title = main + (": "+subtitle if subtitle else "")
    target, cited, venue = words(title), words(src["title"]), words(src["venue"])
    if len(target) < 28 or not cited or re.search(r"[<>]", title):
        return
    authors = m.get("author") or []
    if not authors:
        return
    people = all(a.get("given") and a.get("family") for a in authors)
    lead = authors[0]
    family, given = words(lead.get("family")), words(lead.get("given"))
    complete = words(src["authors"]) in (family+" "+given, given+" "+family) and len(authors) == 1 and people
    first = words(src["authors"]).split(" ")
    if people:
        if len(given.split()[0]) < 2 or not (complete or (" ".join(first)+" ").startswith(family+" "+given+" ")):
            return
        names = "; ".join(plain(a["given"])+" "+plain(a["family"]) for a in authors)
    elif all(a.get("name") for a in authors):
        names = "; ".join(plain(a["name"]) for a in authors)
    else:
        return
    journal = plain((m.get("container-title") or [""])[0])
    publisher = plain(m.get("publisher"))
    kind = m.get("type")
    page = hyphens(m.get("page")).lower()
    url = ((m.get("resource") or {}).get("primary") or {}).get("URL") or ""
    if kind == "journal-article" and people and words(journal):
        volume, issue = plain(m.get("volume")), hyphens(m.get("issue")).lower()
        number = plain(m.get("article-number"))
        ref = hyphens(src["title"]+" "+src["venue"]).lower().rstrip(".")
        if not volume or not m.get("ISSN"):
            return
        if number and re.fullmatch(r"[a-z]?\d+", number):
            if (page and page != number) or not ref.endswith(" "+volume+":"+number.lower()):
                return
            head = ref[:-len(volume+":"+number)-1]
        elif page and page.isdigit() and issue and url.endswith("/"+volume+"/"+issue+"/"+page):
            tail = volume+"("+issue+"):"+page
            compact = re.sub(r"\s*([(:])\s*", r"\1", ref)
            if not compact.endswith(" "+tail):
                return
            head = compact[:-len(tail)-1]
        elif re.fullmatch(r"s\d+-s\d+", page) and re.fullmatch(r"s \d+", issue):
            tail = volume+"("+issue[2:]+"): "+page
            if not ref.endswith(" "+tail):
                return
            head = ref[:-len(tail)-1]
        elif (complete and len(words(journal.split(":")[0]).split()) >= 4
              and re.fullmatch(r"\d+-\d+", page) and issue):
            tail = "("+volume+") "+issue+": "+page
            if not ref.endswith(" "+tail):
                return
            head = ref[:-len(tail)-1]
            journal = journal.split(":")[0]
        else:
            return
        if words(head) != target+" "+words(journal):
            return
        reason = "unique_locator"
    elif kind == "book-chapter" and complete and m.get("ISBN") and re.fullmatch(r"\d+-\d+", page):
        parent = words(journal)
        if len(parent) < 16 or not (" "+parent+" " in " "+venue+" "):
            return
        chapter_venue = hyphens(src["venue"])
        span = re.search(r"\(str\.\s*"+re.escape(page)+r"\)", chapter_venue, re.I)
        if not span:
            return
        imprint = re.sub(r"\s+(?:UK|US)$", "", publisher)
        label = words(chapter_venue[span.end():].split(":")[-1])
        if len(imprint) < 10 or label not in (words(imprint), words(publisher)):
            return
        if cited not in (target, re.sub(r"^\d+ ", "", target), parent+" "+target):
            return
        reason = "unique_chapter"
    elif kind in ("report", "book") and re.search(r"\b(?:working paper|reports?) \d{4,8}$", cited):
        match = re.fullmatch(r"(.+) \((.+?) (?:Working Paper|Reports?)\s*(\d{4,8})\)", src["title"].replace("– ", ""), re.I)
        if not match or words(match[1]) != target:
            return
        series, num = words(match[2]), match[3]
        if not re.match(r"https?://[^/]+/", url) or not re.search(r"/[a-z]?"+num+r"$", m["DOI"], re.I) or not re.search(r"/[a-z]?"+num+r"(?:\.pdf)?$", url, re.I):
            return
        if people:
            if not complete or words(src["venue"].split(":")[-1]) != words(publisher) or series != "".join(x[0] for x in words(publisher).split() if x != "of"):
                return
        else:
            org = words(names)
            if not (len(authors) == 1 and len(org) >= 6 and words(src["authors"]).endswith(" "+org)
                    and words(src["venue"].split(":")[-1]) == org and series == org+" publications"):
                return
        reason = "unique_report"
    elif kind in ("monograph", "book", "edited-book") and m.get("ISBN") and len(target) >= 36:
        if people:
            if not (complete and target == cited and len(publisher) >= 8 and
                    words(src["venue"].split(":")[-1]) == words(publisher)):
                return
        else:
            org = words(lead["name"])
            if not (len(org) >= 4 and org == words(src["authors"]) == words(publisher)
                    and words(src["venue"].split(":")[-1]) == org+" publishing"
                    and target == cited+" "+src["year"]):
                return
        reason = "unique_book"
    else:
        return
    return reason, dict(doi=m["DOI"], title=title, authors=names, year=src["year"], venue=src["venue"])


def evaluate(src, index):
    reason, proposal = journal_result(src, index)
    if reason not in ("no_coordinates", "no_journal") or len(src["venue"]+src["title"]) > 1500:
        return reason, proposal
    found = []
    for key, record, m in index[None]:
        match = special_rule(src, m)
        if match:
            found.append((key, record, m, match))
    if not found:
        return reason, proposal
    if len(found) != 1:
        return "conflicting_dois", None
    key, record, m, match = found[0]
    error = registry_error(src, key, record, m)
    return (error, None) if error else match


def journal_result(src, index):
    coords = coordinates(src)
    if not coords:
        return "no_coordinates", None
    head, volume, issue, pages = coords
    candidates = []
    for key, record, m in index[volume, pages]:
        journals = [words(j) for j in m.get("container-title") or []]
        if journals and journals[0] and head.endswith(" "+journals[0]):
            candidates.append((key, record, m, head[:-len(journals[0])-1]))
    if len(candidates) != 1:
        return ("conflicting_dois" if candidates else "no_journal"), None
    key, record, m, cited = candidates[0]
    if issue and issue != hyphens(m.get("issue")):
        return "issue_conflict", None
    error = registry_error(src, key, record, m)
    if error:
        return error, None
    doi = m["DOI"]
    title = plain((m.get("title") or [""])[0])
    subtitle = plain((m.get("subtitle") or [""])[0])
    if subtitle:
        title += ": "+subtitle
    if not title or re.search(r"[<>]", title) or not words(src["title"]):
        return "title_conflict", None
    reported = words(title)
    a, b = cited.replace(" ", ""), reported.replace(" ", "")
    exact = a == b or (not src["venue"] and cited == reported+" the")
    # Allow a missing definite article. Longer typos need a longer title.
    article = len(b) >= 30 and cited.split().count("the") == reported.split().count("the")+1 and (
        cited.split()[:cited.split().index("the")] + cited.split()[cited.split().index("the")+1:] == reported.split())
    if not (exact or article or (48 <= len(b) <= 500 and re.findall(r"\d+", a) == re.findall(r"\d+", b)
                                 and near(a, b, 3 if len(b) >= 80 else 2))):
        return "title_conflict", None
    authors = m.get("author") or []
    if not author_ok(src["authors"], authors, exact):
        return "author_conflict", None
    venue = plain(m["container-title"][0])+" "+volume
    if issue:
        venue += "("+issue+")"
    return "unique_journal", dict(doi=doi, title=title, year=src["year"], venue=venue+": "+pages,
                                  authors="; ".join(plain(a["given"])+" "+plain(a["family"]) for a in authors))


def selection(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, delimiter=";")
        next(reader)
        return {(r[0].removesuffix(".json")+".json", r[1]) for r in reader if not r[6].strip()}


def run(directory, discovery, registry, output, selected=None):
    sources = {}
    for p in directory.glob("*.json"):
        for s in json.loads(p.read_text(encoding="utf-8"))["sources"]:
            key = p.name, s["id"]
            if key in sources:
                raise ValueError(f"duplicate manuscript reference {key}")
            sources[key] = s
    index = index_registry(json.loads(registry.read_text(encoding="utf-8")))
    rows = []
    seen = set()
    for entry in json.loads(discovery.read_text(encoding="utf-8")):
        key = entry["work"], entry["id"]
        if selected is not None and key not in selected:
            continue
        if selected is None and (entry["status"] == "matched" or not entry["candidates"]):
            continue
        if key in seen:
            raise ValueError(f"duplicate discovery entry {key}")
        seen.add(key)
        source = sources[key]
        original = {k: str(source.get(k) or "") for k in FIELDS}
        proposed = None
        if any(source.get(k) for k in ("url", "urlOrDoi", "doi")):
            reason = "existing"
        elif any(original[k] != entry[k] for k in ("title", "authors", "year")):
            reason = "stale"
        else:
            reason, proposed = evaluate(original, index)
        candidates = entry["candidates"]
        if reason == "unique_book" and any(c.get("doi") and c["doi"].lower() != proposed["doi"].lower()
                                           for c in candidates):
            reason, proposed = "conflicting_dois", None
        suggestions = [{k: c.get(k) or "" for k in ("title", "authors", "year", "url", "provider", "doi")}
                       for c in candidates]
        rows.append(dict(work=key[0], id=key[1], original=original,
                         status="repair" if proposed else "review", reason=reason,
                         discoveryReason=entry.get("reason"), proposed=proposed, suggestions=suggestions))
    if selected is not None and selected != seen:
        raise ValueError("Selected items missing from discovery export")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    with output.with_suffix(".csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["Rad", "Izvor", "Postupak", "Razlog", "Razlog iz pretrage", "Autor", "Naslov", "Godina",
                         "Mjesto objave", "Predloženi autor", "Predloženi naslov", "Predložena godina",
                         "Predloženo mjesto objave", "DOI ili poveznica za provjeru", "Broj kandidata"])
        for r in rows:
            suggestion = r["proposed"] or (r["suggestions"] or [{}])[0]
            line = [r["work"], r["id"], "Ispravak za provjeru registra" if r["proposed"] else "Ručna provjera",
                    REASONS[r["reason"]], r["discoveryReason"], *(r["original"][k] for k in FIELDS),
                    *(suggestion.get(k, "") for k in FIELDS), suggestion.get("doi") or suggestion.get("url"),
                    len(r["suggestions"])]
            writer.writerow(["'"+v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                             else v for v in line])
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "discovery", "registry", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--selection", type=Path)
    args = cli.parse_args()
    result = run(args.directory, args.discovery, args.registry, args.output,
                 selection(args.selection) if args.selection else None)
    print(len(result), "references,", sum(r["status"] == "repair" for r in result), "repair proposals")
