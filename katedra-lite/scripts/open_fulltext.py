"""Public evidence expansion. No login, cookies, redirect following or closed copies."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPException
import ipaddress
import json
from pathlib import Path
import re
import socket
import subprocess
import time
import unicodedata
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlencode, parse_qs
from urllib.request import build_opener, Request
from oa_documents import NoRedirect, doi, DOI
from source_snapshot import digest, extract
from public_pdfs import isolate_article

# Only public editorial, institutional and government domains. No user-provided hosts.
PUBLIC = set("""
aei.pitt.edu repositorio.cepal.org
www.marxists.org www.china-briefing.com jurnal.fh.unpad.ac.id www.euronews.com www.europarl.europa.eu
www.johnstonsarchive.net exportingabortion.com www.vie-publique.fr www.interieur.gouv.fr www.bmi.bund.de
aktualno.hr lokalni.vecernji.hr mingor.gov.hr www.hzjz.hr www.varazdinske-vijesti.hr apjjf.org
www.bbc.com www.universityworldnews.com apnews.com www.theholocaustexplained.org www.dia.mil
www.nato.int zakon.rada.gov.ua www.weareukraine.info www.ucl.ac.uk www.fes-croatia.org
www.tportal.hr www.fifa.com www.britannica.com www.piie.com www.slobodnaevropa.org
www.dw.com www.morh.hr hrvatski-vojnik.hr www.atlanticcouncil.org www.worldbank.org www.opendemocracy.net
www.folkhalsomyndigheten.se baripedia.org hr.wikipedia.org en.wikipedia.org www.vox.com
abcnews.go.com adst.org archives.defense.gouv.fr asean.org bjelovar.info civilna-zastita.gov.hr
cupola.gettysburg.edu ec.europa.eu eur-lex.europa.eu gradonacelnik.hr hkkoi.hr hkm.hr hlidacipes.org
htz.hr hub.jhu.edu in.ambafrance.org jacobin.com japan.kantei.go.jp kse.ua mfin.gov.hr millercenter.org
mint.gov.hr net.hr news.mongabay.com openknowledge.worldbank.org povijest.hr responsiblestatecraft.org
riportal.net.hr rubryka.com slobodnadalmacija.hr supreme.justia.com sustainabledevelopment.un.org talas.rs
travel.state.gov u24.gov.ua unsouthsouth.org uprava.gov.hr varazdinski.net.hr verfassungsblog.de vlada.gov.hr
warwick.ac.uk wrap.warwick.ac.uk www.aa.com.tr www.aljazeera.com www.americasquarterly.org www.bcn.cl
www.biodiritto.org www.bjelovar.hr www.bndes.gov.br www.brookings.edu www.cakovec.hr www.centcom.mil
www.cesi.hr www.ceu.edu www.cfr.org www.cia.gov www.consilium.europa.eu www.csis.org www.defense.gouv.fr
www.dzs.hr www.e-ir.info www.ecb.europa.eu www.econstor.eu www.eia.gov www.enciklopedija.hr
www.energycharter.org www.epicentro.iss.it www.euractiv.com www.europeandatajournalism.eu
www.fdd.org www.fhi.no www.freiheit.org www.fzoeu.hr www.giga-hamburg.de www.globalwitness.org
www.gong.hr www.government.se www.guttmacher.org www.hrw.org www.iaea.org www.ide.go.jp www.ijf.hr
www.imf.org www.institutmontaigne.org www.irs.gov www.izbori.hr www.jamestown.org www.justice.gov
www.leychile.cl www.mofa.go.jp www.msb.se www.nacional.hr www.nationalww2museum.org www.npr.org
www.oecd.org www.ohchr.org www.ombudsman.hr www.piie.com www.racviac.org www.realinstitutoelcano.org
www.robert-schuman.eu www.rts.rs www.sabor.hr www.soa.hr www.sv.uio.no www.theguardian.com www.un.org
www.unwto.org www.verfassungsschutz.de www.whitehouse.gov www.wilsoncenter.org znajznanje.pariter.hr
""".split())
API = "https://api.openaire.eu/search/publications?"
LIMIT = 16*1024*1024


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def safe(url, hosts):
    try:
        p = urlsplit(url)
        return bool(p.scheme == "https" and p.netloc == p.hostname and p.hostname in hosts
                    and not p.fragment and not p.query and (8 < len(p.path) <= 460 or p.hostname == "hrcak.srce.hr" and re.fullmatch(r"/[1-9][0-9]*", p.path))
                    and not re.search(r"[\\\x00-\x20]|%(?:2f|5c|2e|0a|0d)|/\.\.?/|/(?:login|account|admin|logout|subscribe)\b", url, re.I))
    except (ValueError, TypeError):
        return False


class Cache:
    def __init__(self, out, offline):
        self.root = out/"cache"
        self.root.mkdir(parents=True, exist_ok=True)
        self.offline = offline
        self.last = {}
        self.stopped = set()
        for p in self.root.glob("*.json"):
            old = read(p)
            if old.get("stop"):
                self.stopped.add(urlsplit(old["url"]).hostname)

    def get(self, url, hosts, api=False):
        if not (url.startswith((API, "https://api.openaire.eu/graph/v3/research-products?")) if api else safe(url, hosts)):
            return {"error": "scope"}
        host = urlsplit(url).hostname
        key = digest(url.encode())
        meta, raw = self.root/(key+".json"), self.root/(key+".bin")
        if meta.is_symlink() or raw.is_symlink():
            return {"error": "cache-symlink"}
        if meta.exists():
            rec = read(meta)
            if rec.get("url") != url or (rec.get("status") == 200 and (
                    rec.get("file") != raw.name or not raw.is_file() or raw.stat().st_size > LIMIT
                    or digest(raw.read_bytes()) != rec.get("sha256"))):
                return {"error": "cache-integrity"}
            return rec
        if self.offline or host in self.stopped:
            return {"error": "offline-or-paused"}
        rec = dict(url=url, status=0, checkedAt=datetime.now(timezone.utc).isoformat())
        try:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
                raise ValueError("address")
            time.sleep(max(0, self.last.get(host, 0)+(7 if host == "hrcak.srce.hr" else 2)-time.monotonic()))
            self.last[host] = time.monotonic()
            req = Request(url, headers={"User-Agent": "Katedra-Lite/1.0 (open access discovery)"})
            with build_opener(NoRedirect).open(req, timeout=12) as res:
                data = res.read(LIMIT+1)
                if len(data) > LIMIT or res.status != 200:
                    raise ValueError("invalid-size-or-status")
                kind = "JSON" if api else "PDF" if data.startswith(b"%PDF-") else "HTML"
                if kind == "HTML" and (res.headers.get_content_type() != "text/html" or re.search(
                    rb'captcha challenge|security challenge|access denied|request blocked|verify you are human|just a moment|isAccessibleForFree.{1,12}false|subscribe to (?:read|continue|access)|subscribers only', data, re.I)):
                    self.stopped.add(host)
                    rec.update(stop=True, error="restricted")
                else:
                    raw.write_bytes(data)
                    rec.update(file=raw.name, sha256=digest(data), kind=kind, status=200)
        except HTTPError as exc:
            rec.update(status=exc.code)
            if exc.code in (401, 402, 403, 418, 429, 503) or exc.headers.get("Retry-After"):
                self.stopped.add(host)
                rec.update(stop=True)
        except (ValueError, OSError, HTTPException) as exc:
            rec.update(error=type(exc).__name__)
        write(meta, rec)
        return rec


def fetch_many(cache, urls, hosts):
    groups = defaultdict(list)
    for url in dict.fromkeys(urls):
        if safe(url, hosts):
            groups[urlsplit(url).hostname].append(url)
    def group(items):
        return {url: cache.get(url, hosts) for url in items}
    with ThreadPoolExecutor(max_workers=4) as pool:
        return {u: rec for batch in pool.map(group, groups.values()) for u, rec in batch.items()}

# These repository files may only be looked up through an OPEN instance
# explicitly attached to the DOI by OpenAIRE. Access is never inferred from
# the general openness of an article or from a neighbouring record.
OA = set("""
hrcak.srce.hr
eiop.or.at eprints.lse.ac.uk eprints.whiterose.ac.uk www.econ.ucla.edu www.ejog.org
www.socsci.uci.edu academic.oup.com econ-papers.upf.edu link.springer.com
mau.diva-portal.org onlinelibrary.wiley.com openaccess.city.ac.uk openknowledge.worldbank.org
pearl.plymouth.ac.uk pure.uva.nl repub.eur.nl serval.unil.ch www.annualreviews.org
www.cambridge.org www.econstor.eu eprints.nottingham.ac.uk www.wipo.int
""".split())


def array(v):
    return v if isinstance(v, list) else [v] if isinstance(v, dict) else []


def endpoint(keys):
    return API+urlencode({"doi": list(keys), "format": "json", "size": 50}, doseq=True)


def norm(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", value).lower()))


def locations(payload, keys):
    rows = (payload.get("response", {}).get("results") or {}).get("result")
    for record in array(rows):
        paper = record.get("metadata", {}).get("oaf:entity", {}).get("oaf:result", {})
        ids = {doi(x.get("$")) for x in array(paper.get("pid")) if x.get("@classid") == "doi"}
        titles = [x.get("$") for x in array(paper.get("title")) if x.get("@classid") == "main title"]
        if len(ids) != 1 or not ids.issubset(keys) or not titles or not isinstance(titles[0], str):
            continue
        key = next(iter(ids))
        for child in array((paper.get("children") or {}).get("instance")):
            if (child.get("accessright") or {}).get("@classid") != "OPEN":
                continue
            nested = {doi(x.get("$")) for x in array(child.get("pid")) if x.get("@classid") == "doi"}
            if nested and nested != ids:
                continue
            links = array(child.get("url"))
            for obj in array(child.get("webresource")):
                links.extend(array(obj.get("url")))
            for item in links:
                if not isinstance(item.get("$"), str):
                    continue
                url = re.sub("^http://", "https://", item["$"])
                if safe(url, OA) and (url.lower().endswith(".pdf") or "/pdf" in url):
                    yield key, titles[0], url


def search(keys, cache):
    links, queries = defaultdict(dict), {}
    keys = sorted(set(keys))
    remaining = set(keys)
    batches = []
    for path in sorted(cache.root.glob("*.json")):
        old = read(path)
        u = old.get("url", "")
        if not u.startswith(API) or old.get("status") != 200:
            continue
        chunk = parse_qs(urlsplit(u).query).get("doi", [])
        if (len(chunk) <= 10 and all(doi(k) == k for k in chunk)
                and u == endpoint(chunk) and remaining.intersection(chunk)):
            batches.append(chunk)
            remaining.difference_update(chunk)
    missing = sorted(remaining)
    batches.extend(missing[i:i+10] for i in range(0, min(len(missing), 500), 10))
    for part in batches:
        url = endpoint(part)
        rec = cache.get(url, set(), api=True)
        for k in part:
            queries[k] = url
        if rec.get("status") != 200:
            continue
        try:
            for k, title, pdf in locations(read(cache.root/rec["file"]), part):
                if k in keys:
                    links[k][pdf] = title
        except (ValueError, KeyError, TypeError):
            continue
    return links, queries


def target_candidates(entries, cache):
    from discover_openalex import batches, endpoint as by_title, candidate
    terms = defaultdict(list)
    for work, source in entries:
        title = norm(source.get("title") or "")
        if 20 <= len(title) <= 180:
            terms[title].append((work, source))
    for part in list(batches(terms, "openaire"))[:25]:
        rec = cache.get(by_title("openaire", part), set(), api=True)
        if rec.get("status") != 200:
            continue
        try:
            rows = read(cache.root/rec["file"]).get("results") or []
        except (ValueError, AttributeError):
            continue
        for row in rows:
            c = candidate("openaire", row, rec["checkedAt"])
            if not c or not doi(c["doi"]):
                continue
            title = norm(c["title"])
            for work, source in terms.get(title, []):
                surname = norm(str(source.get("authors") or "").split(",")[0])
                if (len(surname) >= 3 and surname in norm(c["authors"]).split()
                        and c["year"] == str(source.get("year", ""))[:4]):
                    yield dict(c, work=work, id=source["id"])


def hit(title, text):
    phrase = norm(title)
    return (len(phrase) >= 13 and len(phrase.split()) >= 3
            and " "+phrase+" " in " "+norm(text)+" ")


def archive_cover(url, title, page):
    """Match the full heading on a repository cover, retaining the original text."""
    cover = norm(re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", page))
    if urlsplit(url).hostname == "aei.pitt.edu":
        return len(norm(title)) >= 30 and hit(title, cover)
    if urlsplit(url).hostname != "repositorio.cepal.org":
        return False
    # CEPAL catalogues the series and issue separately from the article title.
    m = re.fullmatch(r"(.{30,}) \(CEPAL Review (\d+)\)", title, re.I)
    if not m or not cover.startswith("cepal review "+m[2]+" "):
        return False
    body = norm(m[1])
    first, _, tail = body.partition(" ")
    return any(hit(t, cover) for t in (body, first+"s "+tail))


def bind(key, title, doc, catalog=""):
    """Match the cited heading independently of bibliographic approval."""
    text, raw = doc["text"], doc["url"]
    if (digest(text.encode()) != doc["textSha256"] or not re.fullmatch("[a-f0-9]{64}", doc["sha256"])
            or len(text.strip()) < 1200):
        return
    identifier = doi(key)
    if identifier:
        if (not key.lower().startswith("https://doi.org/") or not safe(raw, OA)
                or doc["kind"] != "PDF" or not hit(title, catalog)):
            return
        printed = {m[1].lower().rstrip(".,;") for m in DOI.finditer(text[:3200])}
        if printed and identifier not in printed:
            return
    elif key != raw or not safe(raw, PUBLIC):
        return
    if doc["kind"] == "PDF":
        if len(doc["pages"]) < 2 or text != "\f".join(doc["pages"]) or not (
                hit(title, text[:8000]) or archive_cover(raw, title, doc["pages"][0])):
            return
    elif doc["kind"] == "HTML":
        if (doc["pages"] or not hit(title, doc["title"]) or (len(text) < 4000 and doc.get("extraction") != "article") or
                len([line for line in text.splitlines() if len(line.strip()) >= 135]) < 4
                or re.search(r"paywall|purchase access|get access to the full|subscribe to read|sign in to continue|subscribers only|subscribe to access|download citation", text, re.I)):
            return
    else:
        return
    via = "openaire-open" if identifier else "public"
    if identifier and urlsplit(raw).hostname == "hrcak.srce.hr":
        if not re.fullmatch("https://hrcak.srce.hr/file/[1-9][0-9]*", raw):
            return
        via = "hrcak"
    payload = [key, raw, title, doc["sha256"], doc["textSha256"], via, catalog]
    receipt = digest(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode())
    return dict(doc, evidenceUrl=raw, openEvidence=dict(title=title, via=via, catalog=catalog, binding=receipt))


def hrcak_links(path, cache, keys, links):
    from discover_local import hrcak_index
    from hrcak_documents import single_pdf
    for row in hrcak_index(path):
        if not row or not row["doi"] or row["doi"] not in keys:
            continue
        page = cache.get(row["url"], OA)
        if page.get("status") == 200 and page.get("kind") == "HTML":
            child = single_pdf((cache.root/page["file"]).read_bytes())
            if child and re.fullmatch("https://hrcak.srce.hr/file/[1-9][0-9]*", child):
                links[row["doi"]].setdefault(child, row["title"])


def run(args):
    cache = Cache(args.out, args.offline)
    base = read(args.skip) if args.skip else {}
    skipped = {doi(u) for u in base if doi(u)}
    rows = {(f.name, s["id"]): s for f in sorted(args.manuscripts.glob("*.json")) for s in read(f)["sources"]}
    requested = {(r["work"], r["id"]) for r in read(args.targets)} if args.targets else set()
    lookups = [(w, s) for (w, i), s in rows.items() if (w, i) in requested and not s.get("urlOrDoi")]
    choices = list(target_candidates(lookups, cache))
    write(args.out/"target-candidates.json", choices)
    for path in args.candidates:
        choices.extend(read(path))
    options, proposed = defaultdict(set), {}
    for row in choices:
        pair = row["work"], row["id"]
        s = rows.get(pair)
        title = row.get("title") or (row.get("original") or {}).get("title", "")
        if not s or pair not in requested or not title or norm(title) != norm(s.get("title") or ""):
            continue
        key = doi(row.get("doi") or row.get("url"))
        url = "https://doi.org/"+key if key else row.get("url", "")
        if key or safe(url, PUBLIC):
            options[pair].add(url)
            if (row.get("proposed") or {}).get("title") and row.get("provider") == "crossref":
                proposed[pair, url] = row["proposed"]["title"]
    jobs = []
    log = []
    for pair, s in rows.items():
        key = s.get("urlOrDoi") or s.get("url")
        if not key and pair not in requested:
            continue
        row = dict(work=pair[0], id=pair[1], target=pair in requested, key=key or "", status="no-linked-location")
        log.append(row)
        keys = [key] if key else sorted(options[pair])
        if len(keys) != 1:
            if keys:
                row.update(status="ambiguous", options=keys)
            continue
        key = keys[0]
        row.update(key=key)
        if key in base or doi(key) in skipped:
            row.update(status="already-present")
        elif not (safe(key, PUBLIC) or doi(key) and key.startswith("https://doi.org/")):
            row.update(status="out-of-scope")
        elif len(norm(s.get("title") or "")) < 13:
            row.update(status="missing-distinctive-title")
        else:
            title = s["title"] if s.get("urlOrDoi") else proposed.get((pair, key), s["title"])
            jobs.append((key, title, row))
    known = [doi(k) for k, _, _ in jobs if doi(k)]
    # Retain catalogue batches for offline replay even where an input was
    # removed or the candidate pool later grew.
    links, queries = search(known, cache)
    if args.hrcak_index:
        hrcak_links(args.hrcak_index, cache, set(known), links)
    files = [u for k in links for u in links[k]]
    direct = [k for k, _, _ in jobs if not doi(k)]
    records = fetch_many(cache, files[:160], OA)
    records.update(fetch_many(cache, direct[:240], PUBLIC))
    accepted, extractions = {}, {}
    for key, title, row in jobs:
        ident = doi(key)
        paths = links.get(ident, {}) if ident else {key: ""}
        row.update(status="no-open-copy" if not paths else "not-retrieved", attempts=[])
        if ident:
            row["registry"] = queries.get(ident)
        for url, citation in paths.items():
            rec = records.get(url, {})
            info = {"url": url, "status": rec.get("status", 0), "reason": rec.get("error", "")}
            row["attempts"].append(info)
            if info["status"] != 200:
                continue
            try:
                if url not in extractions:
                    doc = extract(cache.root, url, rec)
                    if doc["kind"] == "HTML":
                        doc = isolate_article(doc, (cache.root/rec["file"]).read_bytes())
                    extractions[url] = doc
                bound = bind(key, title, extractions[url], citation)
                if bound:
                    if key in accepted and accepted[key]["openEvidence"] != bound["openEvidence"]:
                        row.update(status="duplicate-key-conflict")
                        continue
                    accepted[key] = bound
                    row.update(status="attached", evidenceUrl=url, sha256=bound["sha256"])
                    break
                info["reason"] = "title-or-content-mismatch"
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                info["reason"] = type(exc).__name__
    write(args.out/"lookup.json", log)
    write(args.out/"docs.json", accepted)
    print(len(jobs), "eligible,", len(accepted), "unique additional texts")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manuscripts", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--targets", type=Path)
    p.add_argument("--hrcak-index", type=Path)
    p.add_argument("--skip", type=Path)
    p.add_argument("--candidates", type=Path, action="append", default=[])
    p.add_argument("--offline", action="store_true")
    run(p.parse_args())
