"""Offline cross-check for previously unresolved entries. No remote lookups."""
from collections import defaultdict
import argparse
import unicodedata
from urllib.parse import quote
import json
from pathlib import Path
import re
from datetime import datetime
from book_editions import timestamp
from reconcile_references import registry_error, words, plain, hyphens, near


def compact(s):
    return words(s).replace(" ", "")


def imprint(s):
    value = re.sub(r"^naklada ", "", words(s))
    value = re.sub(r"\bpub corp$", "publishing corporation", value)
    value = re.sub(r" (?:publications|verlag|publishing plc)$", "", value)
    if value.startswith("ministarstvo ") and len(value.split()) >= 6:
        value = value.removesuffix(" republike hrvatske")
    return compact(value)


def author_pair(source, actual):
    """Entire given/family token sequence, allowing documented given initials."""
    raw = words(source).split()
    target = words(actual).split()
    if min(len(raw), len(target)) < 2:
        return False
    variants = [raw]
    if "," in source:
        family, given = source.split(",", 1)
        variants = [words(given+" "+family).split()]
    elif len(raw) == 2:
        variants.append(raw[::-1])
    for tokens in variants:
        if len(tokens[-1]) < 2 or tokens[-1] != target[-1]:
            continue
        if "".join(tokens) == "".join(target):
            return True
        if len(tokens) == 2 and len(target) == 3 and len(target[1]) == 1 and tokens[0] == target[0]:
            return True
        if len(tokens) == len(target) and all(a == b or (len(a) == 1 and b.startswith(a))
                                               for a, b in zip(tokens, target)):
            return True
    return False


def author_match(cited, catalog):
    names = re.split(r"\s+(?:i|and|&)\s+|;", cited)
    parties = re.split(r"\s+and\s+|[,;]", re.sub(r"^(?:edited by|by) ", "", catalog, flags=re.I))
    if len(names) == 1 and len(parties) > 1:
        names = cited.split(",")
    return len(names) == len(parties) and all(author_pair(a, b) for a, b in zip(names, parties))


def edition(s, evidence):
    """Only use complete retained work lists. Ambiguity precedes name comparison."""
    matches = []
    publishers = {imprint(piece) for piece in re.split(r"[:,;]|\.\s+", s["venue"])}
    for work in evidence:
        if not re.fullmatch(r"https://openlibrary\.org/works/OL[1-9]\d*W", work["url"]):
            return
        if not work["entries"] or len(work["entries"]) != work["size"]:
            return
        try:
            if not datetime.fromisoformat(work["checkedAt"]).tzinfo:
                return
        except (ValueError, TypeError):
            return
        for e in work["entries"]:
            if e.get("works") != [{"key": work["url"].removeprefix("https://openlibrary.org")}]:
                return
            if re.findall(r"\b\d{4}\b", e.get("publish_date", "")) != [s["year"]]:
                continue
            main = compact(e.get("title"))
            full = main+compact(e.get("subtitle"))
            target = compact(s["title"])
            if target not in (main, full) or compact(work["title"]) not in (main, full):
                if main.startswith(target) and any(imprint(p) in publishers for p in e.get("publishers", [])):
                    return
                continue
            pub = next((p for p in e.get("publishers", []) if len(imprint(p)) >= 5 and imprint(p) in publishers), None)
            if pub:
                matches.append((work, e, pub))
            elif any(len(q) >= 8 and near(q, imprint(p), 1) for q in publishers for p in e.get("publishers", [])):
                return  # A near-duplicate imprint can veto but never establish identity.
    if len(matches) != 1:
        return
    work, item, pub = matches[0]
    by = item.get("by_statement") or work["authors"]
    if (work["year"] != s["year"] or not author_match(s["authors"], by)
            or not re.fullmatch(r"/books/OL[1-9]\d*M", item["key"])):
        return
    return dict(provider="openlibrary", url="https://openlibrary.org"+item["key"], publisher=pub,
                workUrl=work["url"], catalogAuthors=by, catalogTitle=item["title"], catalogYear=s["year"],
                checkedAt=work["checkedAt"], evidence=evidence)


def crossref_candidate(s, m):
    title = plain((m.get("title") or [""])[0])
    if not title or re.search(r"[<>]", title) or not s["authors"] or not s["venue"]:
        return
    entries = m.get("author") or []
    people = [a for a in entries if a.get("family") and a.get("given")]
    names = "; ".join(plain(a["given"])+" "+plain(a["family"]) for a in people)
    publisher = words(m.get("publisher"))
    journal = plain((m.get("container-title") or [""])[0])
    if m.get("type") == "journal-article" and journal and m.get("ISSN") and words(s["title"]) == words(title):
        # A structured personal author can be accompanied by an institutional address.
        if not people or any(not re.search(r"(?:faculty|fakultet|university|sveučilište)", a.get("name", ""), re.I)
                             or "," not in a["name"] for a in entries if a not in people):
            return
        volume = plain(m.get("volume"))
        issue = hyphens(m.get("issue"))
        pages = hyphens(m.get("page"))
        num = plain(m.get("article-number"))
        ref = re.sub(r"\s+", "", hyphens(s["venue"])).rstrip(".")
        if num and not pages and re.fullmatch(r"\d+", num) and m["DOI"].endswith("-"+volume+"-"+num):
            if not author_pair(s["authors"], names.split(";")[0]):
                return
            tail = volume+"("+num+")"
        elif issue and re.fullmatch(r"\d+-\d+", pages) and author_match(s["authors"], names):
            tail = volume+"("+issue+"):"+pages
        else:
            return
        if not volume or not ref.endswith(tail) or compact(ref[:-len(tail)]) not in [compact(x) for x in journal.split(" / ")]:
            return
    elif m.get("type") in ("book", "edited-book") and m.get("ISBN") and not people and entries:
        names = "; ".join(plain(a.get("name")) for a in entries)
        if (len(publisher) < 4 or not all(a.get("name") for a in entries)
                or publisher != words(s["authors"]) or publisher != words(entries[0]["name"])
                or words(s["venue"].split(":")[-1]) != publisher+" publishing"
                or words(title) != words(s["title"])+" "+s["year"] or len(words(title)) < 36):
            return
    elif m.get("type") == "book-chapter" and m.get("ISBN") and len(people) == len(entries) == 1:
        host = words(journal)
        pages = hyphens(m.get("page"))
        label = words(s["venue"].split(":")[-1])
        uni = re.fullmatch(r"university of (.+) press", publisher)
        if (not uni or label != uni[1]+" university press" or not author_match(s["authors"], names)
                or len(host) < 15 or " "+host+" " not in " "+words(s["venue"])+" "
                or not re.fullmatch(r"\d+-\d+", pages) or "(str. "+pages+")" not in hyphens(s["venue"])
                or len(words(title)) < 64 or not near(words(title), words(s["title"]), 1)
                or re.findall(r"\d+", title) != re.findall(r"\d+", s["title"])):
            return
    else:
        return
    return dict(provider="crossref", doi=m["DOI"], url="https://doi.org/"+m["DOI"],
                proposed=dict(title=title, authors=names, year=s["year"], venue=s["venue"]))


def structured(s, m):
    """High-specificity matches with explicit editorial or publication metadata."""
    title = plain((m.get("title") or [""])[0])
    original, venue = words(s["title"]), words(s["venue"])
    label = words(m.get("publisher"))
    if not title or not s["authors"] or not label or len(words(title)) < 24:
        return
    by = m.get("author") or []
    editors = m.get("editor") or []
    role = m.get("type")
    full = lambda a: plain(a["given"])+" "+plain(a["family"])
    if role in ("book", "edited-book", "monograph") and not by and editors and m.get("ISBN"):
        if (words(title) != original or not all(a.get("given") and a.get("family") for a in editors)
                or len(label) < 6 or not any(words(x) in (label, label.removesuffix(" international publishing"))
                                             for x in s["venue"].split(":"))):
            return
        names = "; ".join(full(a) for a in editors)
        cited = s["authors"].replace(" / ", "; ")
        abbreviated = re.fullmatch(r"(.+) i dr\.?", cited)
        if abbreviated:
            # Numbered editions may differ in editor teams.
            edition = str(m.get("edition-number") or "")
            ordinals = "zero one two three four five six seven eight nine ten".split()
            if (len(editors) < 2 or not author_pair(abbreviated[1], full(editors[0]))
                    or not edition.isdigit() or not 1 <= int(edition) <= 10
                    or not venue.startswith(ordinals[int(edition)]+" edition ")):
                return
        elif not author_match(cited, names):
            return
        names += " (ur.)"
    elif role == "journal-article" and by and m.get("ISSN"):
        journal = plain((m.get("container-title") or [""])[0])
        pages = hyphens(m.get("page"))
        volume, issue = plain(m.get("volume")), plain(m.get("issue"))
        if not (journal and issue and volume and re.fullmatch(r"\d+-\d+", pages)):
            return
        people = [a for a in by if a.get("given") and a.get("family")]
        if not people or any(not re.search(r"university|faculty|sveučilište|fakultet", a.get("name", ""), re.I)
                             or "," not in a["name"] for a in by if a not in people):
            return
        names = "; ".join(full(a) for a in people)
        if len(people) == 2 and s["authors"].count(",") == 3:
            parts = s["authors"].split(",")
            cited = ", ".join(parts[:2])+"; "+", ".join(parts[2:])
        else:
            cited = s["authors"]
        if not author_match(cited, names):
            return
        normal = words(title)
        ref = hyphens(s["venue"]).rstrip(".")
        if original == normal+" "+words(journal) and len(normal) > 40 and re.search(
                r"\bvol\.\s*"+re.escape(volume)+r"\.,\s*br\.\s*"+re.escape(issue)+r"$", ref, re.I):
            pass
        elif not venue and len(people) >= 2 and len(normal) >= 28:
            short = words((m.get("short-container-title") or [""])[0]).split()
            head = words(journal).split()[0]
            if (not short or head != short[0] or len(head) < 5
                    or original != words(title+" "+head+" "+volume+" "+issue+" "+pages)):
                return
            subtitle = plain((m.get("subtitle") or [""])[0])
            if subtitle:
                title += ": "+subtitle
        elif original == normal and len(normal) > 45 and volume.isdigit() and issue.isdigit():
            swapped = re.fullmatch(r"(.+?)\s+"+issue+r"\("+volume+r"\):\s*"+re.escape(pages), ref)
            if (not swapped or int(volume) <= int(issue) or len(words(journal)) < 14
                    or not near(words(swapped[1]), words(journal), 2)):
                return
        elif re.fullmatch(r"<scp>[A-Z]</scp>\s*[^<>]+", title):
            title = re.sub(r"^<scp>([A-Z])</scp>\s*", r"\1", title)
            if original != words(title) or words(ref) != words(journal+" "+volume+" "+issue+" "+pages):
                return
        else:
            return
    else:
        return
    if re.search(r"[<>]", title):
        return
    return dict(provider="crossref", doi=m["DOI"], url="https://doi.org/"+m["DOI"],
                proposed=dict(title=title, authors=names, year=s["year"], venue=s["venue"]))


def isbn_set(item):
    """Check ISBN-10 and ISBN-13 check digits, unify as ISBN-13."""
    result = set()
    for raw in (item.get("isbn_10") or [])+(item.get("isbn_13") or []):
        isbn = re.sub(r"[-\s]", "", raw.upper())
        if re.fullmatch(r"\d{9}[\dX]", isbn):
            if sum((10-i)*(10 if x == "X" else int(x)) for i, x in enumerate(isbn)) % 11:
                continue
            isbn = "978"+isbn[:9]
            isbn += str(-sum((1+i%2*2)*int(x) for i, x in enumerate(isbn)) % 10)
        if re.fullmatch(r"97[89]\d{10}", isbn) and not sum((1+i%2*2)*int(x) for i, x in enumerate(isbn)) % 10:
            result.add(isbn)
    return result


def same_edition(s, evidence):
    """Consolidate duplicates only with a shared valid ISBN and matching author statement."""
    target = compact(s["title"])
    labels = {imprint(piece) for piece in re.split(r"[:,;]|\.\s+", s["venue"])}
    matches = []
    for work in evidence:
        if (not re.fullmatch(r"https://openlibrary\.org/works/OL[1-9]\d*W", work["url"])
                or len(work["entries"]) != work["size"] or not work["entries"]):
            return
        for e in work["entries"]:
            if e.get("works") != [{"key": work["url"].removeprefix("https://openlibrary.org")}]:
                return
            if re.findall(r"\b\d{4}\b", e.get("publish_date", "")) != [s["year"]]:
                continue
            main = compact(e.get("title"))
            if not main or not (main.startswith(target) or target == main+compact(e.get("subtitle"))):
                continue
            pubs = e.get("publishers") or []
            pub = next((p for p in pubs if len(imprint(p)) >= 5 and imprint(p) in labels), "")
            university = next((p for p in pubs if ", University of " in p and
                               words(p.replace(", University of ", ", ")) == words(s["venue"])
                               and len(words(p).split()) >= 5), "")
            acronym = next((p for p in pubs if len(p) >= 4 and p.isupper() and
                            imprint(p)+"press" in labels), "")
            expanded = any("".join(w[0] for w in words(p).split() if w != "of")+"press" in labels
                           and len(words(p).split()) >= 4 for p in pubs)
            abbreviation = re.fullmatch(r"(.+) i (?:sur|dr)\.?", s["authors"])
            named = ""
            if abbreviation and e.get("by_statement") and e.get("subtitle"):
                first, *rest = e["by_statement"].split(",")
                subtitle = words(e["subtitle"])
                if (rest and len(subtitle) >= 20 and main == target and words(s["venue"]).startswith(subtitle+" ")
                        and author_pair(abbreviation[1], first) and len(words(abbreviation[1]).split()) >= 2
                        and min(map(len, words(abbreviation[1]).split())) >= 2):
                    named = next((p for p in pubs if words(p).endswith(" pub") and
                                  compact(words(p)[:-4]) in labels and len(compact(p)) >= 12), "")
            if not pub and not named and not university and not acronym and not expanded and not any(
                    len(q) >= 8 and near(q, imprint(p), 1) for q in labels for p in pubs):
                continue
            by = re.split(r"\s*;\s*(?:foreword by|edited by|ein gespräch)\b", unicodedata.normalize("NFC", plain(e.get("by_statement"))), flags=re.I)[0]
            by = by or work["authors"]
            if not (named or author_match(s["authors"], by)) or not isbn_set(e):
                return
            exact = target in (main, main+compact(e.get("subtitle")))
            rank = (int(exact), int(bool(pub)), int(len(pubs) == 1), int(bool(e.get("by_statement"))))
            matches.append((rank, work, e, pub or university or acronym or named, by, bool(named)))
    if not matches:
        return
    shared = set.intersection(*(isbn_set(x[2]) for x in matches))
    matches.sort(key=lambda x:x[0], reverse=True)
    rank, work, item, pub, by, named = matches[0]
    if (not shared or not rank[0] or not pub or (len(matches) > 1 and rank == matches[1][0])
            or work["year"] != s["year"] or not timestamp(work.get("checkedAt"))
            or not re.fullmatch(r"/books/OL[1-9]\d*M", item["key"])):
        return
    if len(matches) == 1 and ", University of " not in pub and not named:
        return
    return dict(provider="openlibrary", url="https://openlibrary.org"+item["key"], publisher=pub,
                workUrl=work["url"], catalogAuthors=by, catalogTitle=item["title"], catalogYear=s["year"],
                checkedAt=work["checkedAt"], evidence=evidence, isbn=sorted(shared)[0])


def chapter_or_article(s, m, record, registry):
    title = plain((m.get("title") or [""])[0])
    names = m.get("author") or []
    if not names or not all(a.get("given") and a.get("family") for a in names):
        return
    authors = "; ".join(plain(a["given"])+" "+plain(a["family"]) for a in names)
    journal = plain((m.get("container-title") or [""])[0])
    v, issue, pages = plain(m.get("volume")), plain(m.get("issue")), hyphens(m.get("page"))
    if m.get("type") == "journal-article" and v and issue and m.get("ISSN") and re.fullmatch(r"\d+-\d+", pages):
        expected = journal.split(":")[0]+" "+v+"("+issue+"): "+pages
        if words(s["venue"]) != words(expected):
            return
        if words(s["title"]) == words(title) and len(title) >= 60:
            if (len(names) < 2 or len(words(journal.split(":")[0]).split()) < 4
                    or words(s["authors"]) != words(names[0]["family"])+" i dr"):
                return
        else:
            pm = record["body"].get("medline") or {}
            if (pm.get("source") != "MED" or not pm.get("pmid") or pm.get("doi") != m["DOI"]
                    or pm.get("journalVolume") != v or pm.get("issue") != issue or pm.get("pageInfo") != pages
                    or pm.get("pubYear") != s["year"] or words(pm.get("title")) != words(s["title"])
                    or not any(x in (pm.get("journalIssn") or "").split("; ") for x in m["ISSN"])
                    or not re.fullmatch(re.escape(words(s["title"]))+r" table \d+", words(title))
                    or not author_match(s["authors"], authors)):
                return
            title = s["title"]
    elif m.get("type") == "edited-book" and len(names) == 1 and not pages and words(title) == words(s["title"]):
        match = re.fullmatch(r"(10\.\d{4,9}/[a-z]+/(97[89]\d{10}))\.013\.\d+", m["DOI"], re.I)
        if not match or len(title) < 30:
            return
        key = "https://api.crossref.org/works/"+quote(match[1]+".001.0001", safe="").lower()
        parent = registry.get(key, {})
        host = parent.get("body", {}).get("message") or {}
        editors = m.get("editor") or []
        if (registry_error(s, key, parent, host) or match[2] not in (host.get("ISBN") or [])
                or not m.get("publisher") or host.get("publisher") != m["publisher"]
                or len(editors) != 1 or editors != host.get("editor")):
            return
        editor = words(editors[0]["given"]+" "+editors[0]["family"])
        book = words(host["title"][0])
        venue = words(s["venue"])
        if not (venue.startswith("u "+editor+" ur "+book+" ") and venue.endswith(" "+words(m["publisher"]))):
            return
        actual = names[0]
        if sorted(words(s["authors"]).split()) != sorted(words(authors).split()):
            if (words(s["authors"]).replace("ph", "f") != words(actual["family"]+" "+actual["given"]).replace("ph", "f")):
                return
    else:
        return
    return dict(provider="crossref", doi=m["DOI"], url="https://doi.org/"+m["DOI"],
                proposed=dict(title=title, authors=authors, year=s["year"], venue=s["venue"]))


def run(targets, registry, books, editions):
    catalog = defaultdict(list)
    for hit in books:
        if hit.get("provider") == "openlibrary" and not hit.get("doi"):
            catalog[hit["work"], hit["id"]].append(hit)
    resolved = []
    for row in targets:
        s = row["original"]
        if not all(s.get(k) for k in ("authors", "title", "year")):
            continue
        hits = []
        for key, record in registry.items():
            m = record.get("body", {}).get("message") or {}
            if not registry_error(s, key, record, m):
                hit = crossref_candidate(s, m) or structured(s, m) or chapter_or_article(s, m, record, registry)
                if hit:
                    hits.append(hit)
        if len(hits) > 1:
            continue
        if not hits:
            evidence = []
            for h in catalog[row["work"], row.get("oldId", row["id"])]:
                data = editions.get(h["url"], {})
                evidence.append(dict(url=h["url"], title=h["title"], authors=h["authors"], year=h["year"],
                                     checkedAt=data.get("checkedAt"), size=data.get("size"),
                                     entries=[{k: e[k] for k in ("key","title","subtitle","publish_date","works",
                                              "publishers","by_statement","isbn_10","isbn_13") if k in e} for e in data.get("entries", [])]))
            hit = edition(s, evidence) or same_edition(s, evidence)
        else:
            hit = hits[0]
        if hit:
            resolved.append(dict(**row, **hit))
    return resolved


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("target", "registry", "books", "editions", "output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    result = run(*(json.loads(p.read_text(encoding="utf-8")) for p in (args.target, args.registry, args.books, args.editions)))
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    print(len(result))
