"""Discover public full-text candidates from DOIs. Never treats retrieval as verification.

python oa_documents.py --manuscripts linked --discovery discovery.json \
  --crossref registry.json --crossref raw-candidates.json --out output
Use --offline for a network-free replay from the same directory.
Optional --reuse is a trusted local manifest keyed by DOI URL. Each entry
provides url, sha256 and checkedAt for a public PDF in oa-cache/<sha256>.bin. Online runs
send only DOI batches to Europe PMC and Crossref. The downloader requests
public article and PDF URLs from recognised hosts, without cookies or logins.
Use one process per cache and preserve the log to respect stopped hosts.
"""
import argparse
from datetime import datetime, timezone
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
import time
import unicodedata
from urllib.error import HTTPError
from urllib.parse import parse_qs, urljoin, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from source_snapshot import digest, extract
from hrcak_documents import single_pdf


# Exact hosts, never suffix matches. The local manuscript never supplies a
# download URL. Public journal sites expose PDF URLs on their article pages.
JOURNALS = set("""
hrcak.srce.hr www.rsp.hr rsp.hr journals.uj.ac.za journals.um.si ojs.inz.si
securityanddefence.pl www.scielo.br www.athensjournals.gr recyt.fecyt.es
revistalogos.policia.edu.co revistacriminalidad.policia.gov.co jcea.agr.hr
www.urbaniizziv.si scholarworks.wmich.edu scholar.smu.edu ecollections.law.fiu.edu
www.sic-journal.org sic-journal.org connections-qj.org isij.eu www.nber.org
eltrimestreeconomico.com.mx www.eltrimestreeconomico.com.mx ijanr.cl
openknowledge.worldbank.org documents.worldbank.org publications.iadb.org
""".split())
PUBLISHERS = set("""
link.springer.com www.cambridge.org www.mdpi.com mdpi-res.com www.tandfonline.com
onlinelibrary.wiley.com obgyn.onlinelibrary.wiley.com journals.sagepub.com
www.taylorfrancis.com academic.oup.com gh.bmj.com jme.bmj.com www.sciencedirect.com
linkinghub.elsevier.com www.sciendo.com reference-global.com www.degruyter.com
www.degruyterbrill.com bmcpublichealth.biomedcentral.com conflictandhealth.biomedcentral.com
bmcmedethics.biomedcentral.com bmcinthealthhumrights.biomedcentral.com
globalizationandhealth.biomedcentral.com reproductive-health-journal.biomedcentral.com
""".split())
API = {"www.ebi.ac.uk", "api.crossref.org"}
ARTICLES = JOURNALS | PUBLISHERS | {"europepmc.org"}
MAX_BYTES = 24 * 1024 * 1024
MAX_TOTAL = 384 * 1024 * 1024
UA = "Katedra-Lite/1.0 (open access discovery)"
DOI = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/[-a-z0-9._;()/:+]+)", re.I)


def doi(value):
    m = DOI.fullmatch(value.strip()) if isinstance(value, str) else None
    return m[1].lower() if m else ""


def identifiers(folder, discovery):
    rows = [s for p in sorted(folder.glob("*.json")) for s in load(p)["sources"]]
    if discovery:
        rows.extend(s for r in load(discovery) for s in r["candidates"])
    return list(dict.fromkeys(d for s in rows for k in ("doi", "urlOrDoi", "url") if (d := doi(s.get(k)))))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def registry(paths):
    result = {}
    for path in paths:
        raw = load(path)
        rows = (x.get("raw", {}) for x in raw) if isinstance(raw, list) else (
            x.get("body", {}).get("message", {}) for x in raw.values())
        for row in rows:
            key = doi(row.get("DOI"))
            if key:
                result.setdefault(key, {}).update(row)
    return result


def allowed(url, hosts=ARTICLES):
    if not isinstance(url, str) or len(url) > 2500 or re.search(r"[\s\\#\x00-\x1f]", url):
        return False
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and parts.netloc in hosts and parts.path.startswith("/")
    except ValueError:
        return False


def secure(url):
    return re.sub("^http://", "https://", url) if isinstance(url, str) else ""


def stamp():
    return datetime.now(timezone.utc).isoformat()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Reader:
    def __init__(self, out, offline):
        self.cache = out / "oa-cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.log = out / "oa-requests.json"
        self.records = load(self.log) if self.log.exists() else {}
        self.offline = offline
        self.last = {}
        self.stopped = {x["host"] for x in self.records.values() if x.get("stop")}
        self.total = self.calls = 0

    def get(self, url, api=False):
        for _ in range(4):
            if not allowed(url, API if api else ARTICLES):
                return
            host = urlsplit(url).hostname
            path = self.cache / (digest(url.encode())+".bin")
            if url in self.records:
                rec = self.records[url]
                if rec.get("url") != url or rec.get("host") != host:
                    return
                if rec.get("redirect"):
                    url = rec["redirect"]
                    continue
                if rec["status"] != 200 or rec.get("stop"):
                    return
                if (rec.get("file") != path.name or path.is_symlink() or not path.is_file()
                        or path.stat().st_size > MAX_BYTES):
                    return
                data = path.read_bytes()
                return (rec, data) if digest(data) == rec["sha256"] else None
            if self.offline or host in self.stopped or self.total >= MAX_TOTAL or self.calls >= 500:
                return
            gap = 12 if host in {"hrcak.srce.hr", "europepmc.org"} else 2
            time.sleep(max(0, self.last.get(host, 0)+gap-time.monotonic()))
            self.last[host] = time.monotonic()
            self.calls += 1
            rec = dict(url=url, host=host, status=0, checkedAt=stamp())
            self.records[url] = rec
            try:
                request = Request(url, headers={"User-Agent": UA,
                                  "Accept": "application/json" if api else "application/pdf,text/html"})
                with build_opener(NoRedirect).open(request, timeout=16) as response:
                    data = response.read(MAX_BYTES+1)
                    self.total += len(data)
                    if len(data) > MAX_BYTES or response.status != 200:
                        raise ValueError("invalid response")
                    kind = "JSON" if api else "PDF" if data.startswith(b"%PDF-") else "HTML"
                    if kind == "HTML" and re.search(
                            rb"captcha|security challenge|access denied|request blocked|verify you are human|just a moment",
                            data[:8000], re.I):
                        self.stopped.add(host)
                        rec["stop"] = True
                        return
                    if path.is_symlink():
                        raise ValueError("unsafe path")
                    path.write_bytes(data)
                    rec.update(status=200, file=path.name, sha256=digest(data), kind=kind)
                    return rec, data
            except HTTPError as exc:
                rec["status"] = exc.code
                if exc.code in (401, 403, 418, 429, 503) or exc.headers.get("Retry-After"):
                    self.stopped.add(host)
                    rec["stop"] = True
                    rec["retryAfter"] = exc.headers.get("Retry-After")
                    return
                if exc.code in (301, 302, 303, 307, 308) and not api:
                    url = urljoin(url, exc.headers.get("Location", ""))
                    if allowed(url):
                        rec["redirect"] = url
                        continue
                return
            except (OSError, ValueError, HTTPException) as exc:
                rec["error"] = type(exc).__name__
                return
            finally:
                save(self.log, self.records)


def batches(keys, provider):
    for i in range(0, len(keys), 25):
        part = keys[i:i+25]
        if provider == "pmc":
            yield part, "https://www.ebi.ac.uk/europepmc/webservices/rest/search?"+urlencode(
                dict(format="json", query=" OR ".join('DOI:"'+x+'"' for x in part), pageSize=100))
        else:
            yield part, "https://api.crossref.org/works?"+urlencode(
                dict(filter=",".join("doi:"+x for x in part), select="DOI,title,link,license,resource", rows=25))


def requests_for(items, provider, reader):
    """Reuse identical DOI lookups even when the manuscript order changes."""
    remaining = set(items)
    for url, rec in reader.records.items():
        if not remaining:
            return
        if rec.get("status") != 200 or rec.get("kind") != "JSON" or not allowed(url, API):
            continue
        params = parse_qs(urlsplit(url).query)
        if provider == "pmc":
            ids = re.findall(r'DOI:"([^"]+)"', params.get("query", [""])[0])
        else:
            ids = [s[4:] for s in params.get("filter", [""])[0].split(",") if s.startswith("doi:")]
        part = remaining.intersection(ids)
        if part and url == next(batches(ids, provider))[1]:
            yield part, url
            remaining.difference_update(part)
    yield from batches([k for k in items if k in remaining], provider)


def lookup(keys, reader, papers):
    locations = {}
    missing = [k for k in keys if k not in papers or not papers[k].get("resource")]
    for provider, items in (("pmc", keys), ("crossref", missing)):
        for part, url in requests_for(items, provider, reader):
            got = reader.get(url, api=True)
            if not got:
                continue
            try:
                payload = json.loads(got[1])
            except ValueError:
                continue
            if provider == "pmc":
                for row in payload.get("resultList", {}).get("result", []):
                    key, pmcid = doi(row.get("doi")), row.get("pmcid", "")
                    if (key in part and row.get("isOpenAccess") == row.get("hasPDF") == "Y"
                            and re.fullmatch("PMC[0-9]+", pmcid)):
                        locations[key] = "https://europepmc.org/api/getPdf?pmcid="+pmcid
            else:
                for row in payload.get("message", {}).get("items", []):
                    key = doi(row.get("DOI"))
                    if key in part:
                        papers.setdefault(key, {}).update(row)
    return locations


def locations(paper, pmc):
    if pmc:
        yield pmc
    resource = secure(paper.get("resource", {}).get("primary", {}).get("URL"))
    licensed = any(re.match(r"^https?://creativecommons\.org/(?:licenses|publicdomain)/", x.get("URL", ""))
                   for x in paper.get("license", []))
    if licensed:
        for link in paper.get("link", []):
            url = secure(link.get("URL"))
            if allowed(url) and (link.get("content-type") == "application/pdf" or url.endswith("/pdf")):
                yield url
    if allowed(resource, ARTICLES if licensed else JOURNALS):
        yield resource


def norm(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold()))


def fulltext(doc, key, paper):
    text = doc["text"]
    if len(text.split()) < 700:
        return False
    # Reject a different DOI and unrelated landing pages. Metadata is never
    # transferred from the registry to a retrieved document.
    tagged = doc["metadata"].get("citation_doi") or doc["metadata"].get("bepress_citation_doi")
    if tagged and doi(tagged) != key:
        return False
    head = text[:4200].lower()
    printed = {m[1].rstrip(".,;") for m in DOI.finditer(head)}
    title = norm((paper.get("title") or [""])[0])
    # An explicit different DOI cannot be repaired by a coincidental title.
    if printed and key not in printed:
        return False
    if key not in printed and not (len(title) > 12 and title in norm(head)):
        return False
    if doc["kind"] == "PDF":
        return len(doc["pages"]) >= 2
    return bool(tagged and len(text.split()) > 1800 and
                re.search(r"(?im)^\s*(?:\d+\.?\s+)?(?:Introduction|Uvod)\s*$", text) and
                re.search(r"(?im)^\s*(?:References|Literatura|Bibliography)\s*$", text) and
                not re.search("paywall|purchase access|get access to the full|subscribe to read", text, re.I))


def download(reader, key, paper, pmc, attempts):
    for url in dict.fromkeys(locations(paper, pmc)):
        attempts.append(url)
        got = reader.get(url)
        if not got:
            continue
        rec, data = got
        doc = extract(reader.cache, rec["url"], rec)
        if doc["kind"] == "HTML":
            meta = doc["metadata"]
            tag = meta.get("citation_doi") or meta.get("bepress_citation_doi")
            if tag and doi(tag) != key:
                continue
            pdf = (single_pdf(data) if rec["host"] == "hrcak.srce.hr"
                   else meta.get("citation_pdf_url") or meta.get("bepress_citation_pdf_url"))
            if pdf:
                dest = urljoin(rec["url"], secure(pdf))
                if allowed(dest) and dest not in attempts:
                    attempts.append(dest)
                    pdf_data = reader.get(dest)
                    if pdf_data and pdf_data[0]["kind"] == "PDF":
                        child = extract(reader.cache, pdf_data[0]["url"], pdf_data[0])
                        if fulltext(child, key, paper):
                            return child
        if fulltext(doc, key, paper):
            return doc


def reused(reader, key, paper, item):
    if not item or not allowed(item.get("url")) or not re.fullmatch("[a-f0-9]{64}", item.get("sha256", "")):
        return
    try:
        if datetime.fromisoformat(item.get("checkedAt", "")).tzinfo is None:
            return
        path = reader.cache / (item["sha256"]+".bin")
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return
        doc = extract(reader.cache, item["url"], dict(item, status=200, kind="PDF", file=path.name))
        if doc["kind"] == "PDF" and fulltext(doc, key, paper):
            return doc
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        return


def collect(folder, discovery, indexes, out, offline=False, reuse=None):
    keys = identifiers(folder, discovery)
    reader = Reader(out, offline)
    if not keys:
        save(out/"oa-docs.json", {})
        save(out/"oa-log.json", {})
        return {}
    papers = registry(indexes)
    existing = load(reuse) if reuse else {}
    pmc = lookup(keys, reader, papers)
    docs, log = {}, {}
    for key in keys:
        canonical = "https://doi.org/"+key
        paper = papers.get(key, {})
        entry = dict(attempts=[], status="no_open_location")
        log[canonical] = entry
        try:
            doc = reused(reader, key, paper, existing.get(canonical))
            if doc:
                entry["reused"] = True
            else:
                doc = download(reader, key, paper, pmc.get(key), entry["attempts"])
            if doc:
                doc["evidenceUrl"] = doc["url"]
                docs[canonical] = doc
                entry.update(status="candidate", evidenceUrl=doc["url"], sha256=doc["sha256"])
            elif entry["attempts"]:
                entry.update(status="no_usable_fulltext")
            elif key not in papers:
                entry.update(status="no_catalog_record")
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            entry.update(status="failed", error=type(exc).__name__)
        if len(log) % 25 == 0 or len(log) == len(keys):
            save(out/"oa-docs.json", docs)
            save(out/"oa-log.json", log)
            print(len(log), "of", len(keys), "DOIs,", len(docs), "candidate texts", flush=True)
    return docs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manuscripts", type=Path, required=True)
    parser.add_argument("--discovery", type=Path)
    parser.add_argument("--crossref", action="append", type=Path, default=[])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--reuse", type=Path)
    args = parser.parse_args()
    collect(args.manuscripts, args.discovery, args.crossref, args.out, args.offline, args.reuse)
