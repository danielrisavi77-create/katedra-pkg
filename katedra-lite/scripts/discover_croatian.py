"""Croatian citation candidates from local OAI records and public official texts.

Use --offline for network-free replay. Online, only cited official act titles
are sent to the NN search service. Other lookups use identifiers from local
catalogues, not manuscript links. Hrčak OAI harvesting is a separate step.
Use --no-hr-download during a harvest to avoid concurrent access to Hrčak.
No candidate here establishes authorship, edition or support for a claim.
--conflicts-only regenerates hr-conflicts.json from existing NN records.
Suggestions are reports only. They are never applied to the bibliography.
"""
import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
from difflib import SequenceMatcher
from html import unescape
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
import time
import unicodedata
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
import xml.etree.ElementTree as ET

from discover_local import collect, clean, NS, timestamp
from hrcak_documents import single_pdf
from source_snapshot import digest, extract


NN = "https://narodne-novine.nn.hr"
ACT = re.compile(r"https://narodne-novine\.nn\.hr/clanci/sluzbeni/([0-9]{4})_[0-9]{2}_([0-9]+)_([0-9]+)\.html")
ARTICLE = re.compile(r"https://hrcak\.srce\.hr/[1-9][0-9]*")
URN = re.compile(r"https://urn\.nsk\.hr/urn:nbn:hr:[0-9]+:[0-9]+")
FILE = re.compile(r"https://repozitorij\.fpzg\.unizg\.hr/object/fpzg:([0-9]+)/FILE0")
LABEL = re.compile(r"\b(?:NN|Narodne novine)\s*,?\s*(?:br\.?\s*)?([0-9]{1,3})(?:/([0-9]{4}|[0-9]{2}))?\b", re.I)


def norm(s):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", clean(s)).casefold()))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def safe(url):
    return (ACT.fullmatch(url) or ARTICLE.fullmatch(url) or FILE.fullmatch(url)
            or re.fullmatch(r"https://hrcak\.srce\.hr/file/[1-9][0-9]*", url)
            or re.fullmatch(r"https://narodne-novine\.nn\.hr/search\.aspx\?upit=[a-zA-Z0-9+%_.~-]+"
                            r"&naslovi=da&sortiraj=4&kategorija=1&rpp=200&qtype=3&pretraga=da", url))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Reader:
    def __init__(self, out, offline):
        self.cache = out/"hr-cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.manifest = out/"hr-requests.json"
        self.records = read(self.manifest) if self.manifest.exists() else {}
        self.offline = offline
        self.stopped = {urlsplit(k).hostname for k, v in self.records.items() if v.get("stop")}
        self.last = {}
        self.count = self.total = 0

    def get(self, url):
        if not safe(url):
            return
        host = urlsplit(url).hostname
        path = self.cache/(digest(url.encode())+".bin")
        if path.is_symlink():
            return
        if url in self.records:
            r = self.records[url]
            if (r.get("status") != 200 or r.get("file") != path.name or r.get("url") != url
                    or not path.is_file() or path.stat().st_size > 24*1024*1024):
                return
            data = path.read_bytes()
            return (data, r) if digest(data) == r.get("sha256") else None
        if self.offline or host in self.stopped or self.count >= 200 or self.total >= 320*1024*1024:
            return
        interval = 1.25 if host == "narodne-novine.nn.hr" else 30 if FILE.fullmatch(url) else 7
        time.sleep(max(0, self.last.get(host, 0)+interval-time.monotonic()))
        self.last[host] = time.monotonic()
        self.count += 1
        r = self.records[url] = dict(url=url, checkedAt=datetime.now(timezone.utc).isoformat(), status=0)
        try:
            request = Request(url, headers={"User-Agent": "Katedra/1.0 (academic source discovery)"})
            with build_opener(NoRedirect).open(request, timeout=22) as response:
                data = response.read(24*1024*1024+1)
                self.total += len(data)
                if len(data) > 24*1024*1024 or response.status != 200:
                    return
                kind = "PDF" if data.startswith(b"%PDF-") else "HTML"
                if kind == "HTML" and re.search(
                        rb"captcha|security challenge|access denied|request blocked|verify you are human|just a moment",
                        data[:8000], re.I):
                    self.stopped.add(host)
                    r["stop"] = True
                    return
                path.write_bytes(data)
                r.update(file=path.name, sha256=digest(data), status=200, kind=kind)
                return data, r
        except HTTPError as exc:
            r["status"] = exc.code
            if exc.code in (401, 403, 418, 429, 503) or exc.headers.get("Retry-After"):
                self.stopped.add(host)
                r["stop"] = True
                r["retryAfter"] = exc.headers.get("Retry-After")
        except (OSError, ValueError, HTTPException) as exc:
            r["error"] = type(exc).__name__
        finally:
            save(self.manifest, self.records)


def open_files(directories):
    """Only direct openAccess file links paired with the same master PID."""
    result = {}
    for folder in directories:
        for path in sorted(folder.glob("*.xml")) if folder.is_dir() else [folder]:
            raw = path.read_bytes()
            if b"<!DOCTYPE" in raw.upper():
                raise ValueError("Unexpected DTD")
            for row in ET.fromstring(raw).findall("o:ListRecords/o:record", NS):
                header = row.find("o:header", NS)
                master = row.find("o:metadata/m:modsCollection/m:mods[@ID='master']", NS)
                file = row.find("o:metadata/m:modsCollection/m:mods[@ID='FILE0']", NS)
                if header is None or header.get("status") == "deleted" or master is None or file is None:
                    continue
                if any(clean(item.findtext("m:accessCondition[@type='restriction on access']", namespaces=NS))
                       != "openAccess" for item in (master, file)):
                    continue
                link = clean(file.findtext("m:location/m:url[@access='primary display']", namespaces=NS))
                urn = "https://urn.nsk.hr/"+clean(master.findtext("m:identifier[@type='urn']", namespaces=NS))
                pid = clean(master.findtext("m:identifier[@type='local']", namespaces=NS))
                m = FILE.fullmatch(link)
                if URN.fullmatch(urn) and m and pid == "fpzg:"+m[1]:
                    result[urn] = link
    return result


def search_url(title):
    return NN+"/search.aspx?"+urlencode(dict(upit=title, naslovi="da", sortiraj=4, kategorija=1,
                                           rpp=200, qtype=3, pretraga="da"))


def gazette_links(source, reader):
    url = clean(source.get("urlOrDoi"))
    if ACT.fullmatch(url):
        return [url]
    title = clean(source.get("title"))
    tag = LABEL.search(title+" "+clean(source.get("venue")))
    year = str(source.get("year", ""))[:4]
    if (url or not tag or not re.fullmatch("[0-9]{4}", year) or (tag[2] and not year.endswith(tag[2]))
            or not 8 <= len(title) <= 220 or not re.match(
                r"^(?:Zakon|Pravilnik|Uredba|Rješenje|Odluka|Strategija|Ustav|Nacionalni plan)\b", title, re.I)):
        return []
    query = LABEL.split(title, 1)[0].rstrip(" ,(")
    got = reader.get(search_url(query))
    if not got:
        return []
    links = set()
    for path in re.findall(r'href="(/clanci/sluzbeni/[0-9_]+\.html)"', got[0].decode("utf8", "replace")):
        m = ACT.fullmatch(NN+path)
        if m and m[1] == year and m[2] == tag[1]:
            links.add(NN+path)
    return sorted(links)[:5]


def gazette_record(url, data, record):
    m = ACT.fullmatch(url)
    if not m:
        return
    page = data.decode("utf8", "replace")
    eli = NN+"/eli/sluzbeni/"+"/".join(m.groups())
    if not re.search(r'(?:href|about)="'+re.escape(eli)+'"', page, re.I):
        return

    def field(pattern):
        found = re.search(pattern, page, re.S | re.I)
        return clean(unescape(re.sub(r"<[^>]*>", " ", found[1]))) if found else ""

    title = field(r"<title>(.*?)</title>")
    authority = field(r"Donositelj:</span>(.*?)</td>") or field(r"<h1[^>]*>(.*?)</h1>")
    if title and authority:
        return dict(title=title, authority=authority, eli=eli,
                    checkedAt=record["checkedAt"], sha256=record["sha256"])


def act_name(source):
    return LABEL.split(clean(source.get("title")), 1)[0].rstrip(" ,(")


def mismatch(work, source, url, act):
    """Report differences, never infer that an amendment is the base law."""
    m = ACT.fullmatch(url)
    if not m or act.get("eli") != NN+"/eli/sluzbeni/"+"/".join(m.groups()):
        return
    title = act_name(source)
    tag = LABEL.search(clean(source.get("title"))+" "+clean(source.get("venue")))
    year = str(source.get("year", ""))[:4]
    author = clean(source.get("authors"))
    names = {norm(author), *(norm(x) for x in re.findall(r"\(([^()]+)\)", author))}
    names.update({n.removesuffix(" republike hrvatske") for n in names if n.startswith("ministarstvo ")})
    if "vlada rh" in names:
        names.add("vlada republike hrvatske")
    issues, reasons = [], []
    if ((year.isdigit() and len(year) == 4 and year != m[1])
            or (tag and (tag[1] != m[2] or (tag[2] and not m[1].endswith(tag[2]))))):
        issues.append("edition")
        claimed = f"NN {tag[1]}/{tag[2] or year}" if tag else year
        reasons.append(f"Navod upućuje na {claimed}, a poveznica vodi na NN {m[2]}/{m[1]}, objavu {m[3]}.")
    if title and norm(title) != norm(act["title"]):
        issues.append("title")
        reasons.append(f'Službeni naslov glasi „{act["title"]}”.')
        if re.match(r"zakon o (?:izmjen|dopun)", norm(act["title"])):
            reasons.append("Objava sadrži novelu. Za cjelovit tekst treba provjeriti osnovni zakon i primjenjive izmjene.")
    if author and norm(act["authority"]) not in names:
        issues.append("authority")
        reasons.append(f'Kao donositelj navodi se „{act["authority"]}”, a u radu piše „{author}”.')
    if issues:
        return dict(work=work, id=source["id"], url=url, linked=source.get("urlOrDoi") == url,
                    code=issues[0], issues=issues, reason=" ".join(reasons), official=act)


def correction(report, source, reader):
    """Suggest only a unique title-related ELI record for the precise year and issue."""
    if not report["linked"] or report["code"] != "edition":
        return
    tag = LABEL.search(clean(source.get("title"))+" "+clean(source.get("venue")))
    title = act_name(source)
    year = str(source.get("year", ""))[:4]
    if (not tag or not re.fullmatch(r"[0-9]{4}", year) or tag[2] and not year.endswith(tag[2])
            or not 8 <= len(title) <= 180 or not re.match(
                r"^(?:Zakon|Pravilnik|Uredba|Rješenje|Odluka|Strategija|Ustav|Nacionalni plan)\b", title, re.I)):
        return
    result = reader.get(search_url(title))
    if not result:
        return
    html = result[0].decode("utf8", "replace")
    matches, originals = {}, {}
    for path, label in re.findall(
            r'href="(/clanci/sluzbeni/[0-9_]+\.html)"[^>]*>\s*([^<>]+?)\s*<span class="score"', html):
        link = NN+path
        m = ACT.fullmatch(link)
        if not m:
            continue
        direct = norm(unescape(label)) == norm(title)
        same_issue = year == m[1] and tag[1] == m[2]
        if not same_issue and not direct:
            continue
        if not direct and not (norm(title).startswith("zakon o ") and
                               norm(unescape(label)).endswith("zakona "+norm(title)[6:])):
            continue
        if len(matches) + len(originals) >= 5:
            return
        got = reader.get(link)
        act = gazette_record(link, *got) if got else None
        if not act or norm(act["title"]) != norm(unescape(label)):
            continue
        if same_issue:
            matches[link] = act
        elif direct:
            originals[link] = act
    if len(matches) == 1:
        link, act = next(iter(matches.items()))
        report.update(suggestedUrl=link, suggestedTitle=act["title"], suggestedAuthority=act["authority"],
                      suggestion=act)
        report["reason"] += f' Navedenom broju i godini odgovara „{act["title"]}”.'
    if len(originals) == 1 and norm(title).startswith("zakon o "):
        link, act = next(iter(originals.items()))
        report.update(originalUrl=link, original=act)


def conflict_report(out, refs, offline):
    acts = read(out/"hr-nn.json")
    rows = read(out/"hr.json")
    sources = {(w, s["id"]): s for w, s in refs}
    reader = Reader(out/"corrections", offline)
    reports = []
    for row in rows:
        key = (row["work"], row["id"])
        url = row["url"]
        if row["provider"] != "narodne-novine" or url not in acts or key not in sources:
            continue
        source = sources[key]
        report = mismatch(row["work"], source, url, acts[url])
        if report:
            correction(report, source, reader)
            reports.append(report)
    save(out/"hr-conflicts.json", reports)
    return reports


def priorities(path):
    if not path:
        return set()
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {(r["Rad"]+".json", r["Izvor"]) for r in csv.DictReader(file, delimiter=";")
                if not clean(r["Dodana adresa"])}


def local_index(items):
    index = defaultdict(list)
    for row in items:
        if (row.get("provider") not in ("hrcak", "dabar") or not timestamp(row.get("checkedAt"))
                or not all(clean(row.get(k)) for k in ("authors", "title", "url", "year"))
                or not re.fullmatch("[0-9]{4}", row["year"])):
            continue
        pattern = ARTICLE if row["provider"] == "hrcak" else URN
        if not pattern.fullmatch(row["url"]):
            continue
        for word in set(norm(row["title"]).split()):
            if len(word) >= 4:
                index[word].append(row)
    return index


def candidates(source, index):
    title = norm(source.get("title"))
    if source.get("urlOrDoi") or source.get("doi") or source.get("url") or not title:
        return []
    title = re.sub(r" (?:diplomski|završni|magistarski) rad$", "", title)
    words = set(title.split())
    # A book review often repeats a book title. Require independent credit
    # overlap and preserve the original source year even where it differs.
    credit = clean(source.get("authors"))
    family = credit.split(",", 1)[0] if "," in credit else credit
    names = {w for w in norm(family).split() if len(w) >= 3}
    if not names:
        return []
    by_url = {}
    # Some citation parsers include journal, volume and page range in the
    # title. Use that suffix only to propose the unmodified catalogue row.
    paginated = re.search(r":\s*\d{1,5}\s*[-–—]\s*\d{1,5}\.?$", clean(source.get("title")))
    for word in sorted(words, key=len, reverse=True):
        if len(word) < 4:
            continue
        for row in index.get(word, ()):
            if not names.intersection(norm(row["authors"]).split()):
                continue
            key = norm(row["title"])
            tokens = set(key.split())
            same_year = row["year"] == str(source.get("year", ""))[:4]
            suffix = (paginated and same_year and len(tokens) >= 6 and title.startswith(key+" ")
                      and re.fullmatch(r"(?:[^0-9]+ )?\d+(?: (?:br )?\d+){2,6}", title[len(key)+1:]))
            dangling_volume = (len(tokens) >= 5 and title.startswith(key+" ")
                               and re.fullmatch(r"[^0-9]{3,48} (?:vol|sv)", title[len(key)+1:]))
            overlap = len(words & tokens)/len(words | tokens)
            if key != title and not dangling_volume and (not same_year or (not suffix and (len(words) < 4 or overlap < .5))):
                continue
            similarity = .97 if suffix else SequenceMatcher(None, title, key, autojunk=False).ratio()
            if similarity < .84 or (not suffix and overlap < .68 and similarity < .96):
                continue
            rank = (similarity, same_year, row["checkedAt"])
            if row["url"] not in by_url or rank > by_url[row["url"]][0]:
                by_url[row["url"]] = (rank, row)
    return [{k: row.get(k, "") for k in ("title", "authors", "year", "url", "doi", "provider", "checkedAt", "journal", "issue") if k not in ("journal", "issue") or row.get(k)}
            for _, row in sorted(by_url.values(), key=lambda p: p[0], reverse=True)[:3]]


def prior_snapshot(row, prior, files):
    if not prior or prior.get("kind") != "PDF":
        return
    landing = row["url"]
    url = prior.get("url") or ""
    if row["provider"] == "hrcak":
        if not re.fullmatch(r"https://hrcak\.srce\.hr/file/[1-9][0-9]*", url):
            return
    elif not FILE.fullmatch(url) or files.get(landing) != url:
        return
    title = norm(row["title"])
    text = prior.get("text")
    if (prior.get("landingPage", landing) == landing and prior.get("evidenceUrl", url) == url
            and isinstance(text, str) and len(title) > 8 and title in norm(text[:6000])
            and prior.get("textSha256") == digest(text.encode())
            and re.fullmatch("[a-f0-9]{64}", prior.get("sha256") or "")):
        return dict(prior, landingPage=landing, evidenceUrl=url)


def translated_title(row, pages):
    """Match a translated summary with the same author on the first page."""
    title = norm(row["title"])
    authors = [norm(a) for a in row["authors"].split(";")]
    if row["provider"] != "hrcak" or len(title.split()) < 6 or not all(authors):
        return False
    if not pages or not all(a in norm(pages[0]) for a in authors):
        return False
    for page in pages:
        # The translated summary can precede endnotes or a long bibliography.
        parts = re.split(r"(?im)^\s*(?:summary|abstract|sažetak)\s*[:.]?\s+", page[:1600], maxsplit=1)
        if len(parts) != 2:
            continue
        heading = norm(" ".join(re.split(r" {12,}", line.strip())[0] for line in parts[0].splitlines()
                                if not line.startswith(" "*60)))
        if title in heading and all(author in heading for author in authors):
            return True
    return False


def fulltext(row, reader, files, no_hr):
    url = row["url"]
    if row["provider"] == "hrcak" and not no_hr:
        page = reader.get(url)
        if not page or page[1]["kind"] != "HTML":
            return
        pdf = single_pdf(page[0])
    else:
        pdf = files.get(url)
    if not pdf:
        return
    result = reader.get(pdf)
    if result and result[1]["kind"] == "PDF":
        doc = extract(reader.cache, pdf, result[1])
        title = norm(row["title"])
        if len(title) > 8 and (title in norm(doc["text"][:6000]) or translated_title(row, doc["pages"])
                or (len(title)>=20 and title in norm(doc.get("ocr",{}).get("alternateHeader","")))):
            return dict(doc, landingPage=url, evidenceUrl=pdf)


def run(args):
    out = args.out
    refs = [(f.name, s) for f in sorted(args.manuscripts.glob("*.json")) for s in read(f)["sources"]]
    if args.conflicts_only:
        return conflict_report(out, refs, args.offline)
    reader = Reader(out, args.offline)
    data = collect(args.hrcak_index, args.mods, args.hrcak_cache)
    for path in args.local:
        data.extend(read(path))
    index = local_index(data)
    files = open_files(args.mods)
    old = {}
    for path in args.snapshots:
        old.update(read(path))
    order = priorities(args.priority)
    refs.sort(key=lambda t: (t[0], t[1]["id"]) not in order)
    rows, docs, acts, log = [], {}, {}, []

    def save_all():
        for name, result in (("hr", rows), ("hr-docs", docs), ("hr-nn", acts), ("hr-log", log)):
            save(out/(name+".json"), result)

    for work, source in refs:
        sid = source["id"]
        found = candidates(source, index)
        for url in gazette_links(source, reader):
            got = reader.get(url)
            if not got:
                continue
            act = gazette_record(url, *got)
            if not act:
                continue
            acts[url] = act
            found.append(dict(title=act["title"], authors=act["authority"], year=ACT.fullmatch(url)[1],
                              url=url, doi="", provider="narodne-novine", checkedAt=act["checkedAt"]))
            docs[url] = dict(extract(reader.cache, url, got[1]), landingPage=url, evidenceUrl=url)
        for row in found:
            rows.append(dict(row, work=work, id=sid))
        log.append(dict(work=work, id=sid, priority=(work, sid) in order, urls=[x["url"] for x in found]))
    save_all()
    conflict_report(out, refs, args.offline)
    for row in rows:
        url = row["url"]
        if url in docs:
            continue
        try:
            doc = (prior_snapshot(row, old.get(url), files)
                   or fulltext(row, reader, files, args.no_hr_download))
            if doc:
                docs[url] = doc
                save(out/"hr-docs.json", docs)
            else:
                log.append(dict(work=row["work"], id=row["id"], url=url, error="no-verified-fulltext"))
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            log.append(dict(work=row["work"], id=row["id"], url=url, error=type(exc).__name__,
                            reason=str(exc) if isinstance(exc, ValueError) else "extraction-failed"))
    save_all()
    from hrcak_credit import annotate
    save(out/"hr.json", annotate(rows, docs))
    print(len(refs), "sources,", len(rows), "candidates,", len(docs), "snapshots,", len(acts), "NN records")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manuscripts", type=Path, required=True)
    p.add_argument("--priority", type=Path)
    p.add_argument("--out", type=Path, required=True)
    for flag in ("--local", "--mods", "--hrcak-index", "--hrcak-cache", "--snapshots"):
        p.add_argument(flag, type=Path, action="append", default=[])
    p.add_argument("--conflicts-only", action="store_true")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--no-hr-download", action="store_true")
    run(p.parse_args())
