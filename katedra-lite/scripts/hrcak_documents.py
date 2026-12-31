"""Collect open Hrčak articles explicitly linked by public manuscripts. No inference of claim support.

Run: python3 hrcak_documents.py manuscripts cache-dir [--pdf-dir originals]
Only https://hrcak.srce.hr numeric publication, article and file routes are requested.
No cookies, arbitrary URL fetching, outside redirects, or access challenges.
"""

from pathlib import Path
from urllib.parse import urljoin, urlsplit, parse_qs
from html.parser import HTMLParser
from datetime import datetime, timezone
from time import sleep, monotonic
import json, re, subprocess, argparse

from source_snapshot import extract, digest

ORIGIN = "https://hrcak.srce.hr"
NUM = r"[1-9]\d{0,7}"
LIMIT = 80
MAX_BYTES = 20 * 1024 * 1024
MAX_TOTAL = 250 * 1024 * 1024
TOKEN = re.compile(r'(?<![\w./@-])(?:https?://)?hrcak\.srce\.hr/[^\s<>"\']+', re.I)
BAD = re.compile(
    r"captcha|confirm you.re not a robot|access denied|request blocked|security challenge",
    re.I,
)


def save(p, obj):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    tmp.replace(p)


def load(p):
    return json.loads(p.read_text(encoding="utf8")) if p.exists() else {}


def trusted(s):
    """Recognize known identifiers and reconstruct an HTTPS request from scratch."""
    if (
        not isinstance(s, str)
        or not s
        or len(s) > 400
        or re.search(r"[\s\\\x00-\x1f]", s)
    ):
        return
    if s.lower().startswith("hrcak.srce.hr/"):
        s = "https://" + s
    try:
        p = urlsplit(s)
    except ValueError:
        return
    if p.scheme not in ("http", "https") or p.netloc.lower() != "hrcak.srce.hr":
        return
    if p.fragment and not re.fullmatch(r"page=\d{1,4}", p.fragment):
        return
    if not p.query:
        m = re.fullmatch(
            r"/(?:index\.php/)?(?:(?:en|hr)/)?(?:(file|clanak|article)/)?("
            + NUM
            + r")/?",
            p.path,
        )
        if m:
            return ORIGIN + "/" + ((m[1] + "/") if m[1] else "") + m[2]
    if p.path in ("/", "/index.php"):
        args = parse_qs(p.query, keep_blank_values=True)
        if set(args) - {"show", "id_clanak_jezik", "lang", "id_clanak"}:
            return
        if args.get("lang", ["hr"]) not in (["hr"], ["en"]):
            return
        if args.get("show") != ["clanak"]:
            return
        if "id_clanak_jezik" in args and "id_clanak" in args:
            return
        key = "id_clanak_jezik" if "id_clanak_jezik" in args else "id_clanak"
        n = args.get(key, [])
        if len(n) == 1 and re.fullmatch(NUM, n[0]):
            return ORIGIN + "/index.php?show=clanak&" + key + "=" + n[0]


def candidates(path, cache_dir):
    stamp = digest(path.read_bytes())
    cache = cache_dir / (stamp + ".links.json")
    if cache.exists():
        return load(cache)
    links = set()
    for cmd in (
        ["pdftotext", "-layout", str(path), "-"],
        ["pdfinfo", "-url", str(path)],
    ):
        p = subprocess.run(cmd, capture_output=True, timeout=45, check=True)
        t = p.stdout.decode("utf8", "replace")
        t = re.sub(
            r"(?i)(hrcak\.srce\.hr/(?:index\.php\?show=clanak&|(?:en|hr)/|file/|clanak/)?)\s*\n\s*",
            r"\1",
            t,
        )
        for match in TOKEN.finditer(t):
            s = match[0].rstrip(").,;:]}»”")
            if trusted(s):
                links.add(s)
            if len(links) >= LIMIT:
                break
    save(cache, sorted(links))
    return sorted(links)


def inputs(manuscripts, originals, cache_dir):
    bykey = {}

    def add(key, p):
        if trusted(key):
            bykey.setdefault(key, set()).add(p.stem)

    for p in sorted(manuscripts.glob("*.json")):
        if p.is_symlink() or p.stat().st_size > 8_000_000:
            continue
        for s in load(p).get("sources", [])[:500]:
            if isinstance(s, dict):
                add(s.get("urlOrDoi") or s.get("url"), p)
    for p in sorted(originals.glob("*.pdf")) if originals else []:
        if p.is_symlink() or p.stat().st_size > 50_000_000:
            continue
        try:
            for s in candidates(p, cache_dir):
                add(s, p)
        except (OSError, subprocess.SubprocessError) as err:
            print(p.stem, type(err).__name__, file=sys.stderr)
    return {k: sorted(v) for k, v in bykey.items()}


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = []
        self.pdf = []
        self.croatian = set()
        self.current = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        link = (
            a.get("href")
            if tag == "a"
            else a.get("content")
            if tag == "meta" and a.get("name") == "citation_pdf_url"
            else None
        )
        if not link:
            return
        try:
            link = trusted(urljoin(ORIGIN + "/", link))
        except ValueError:
            return
        if link and link.startswith(ORIGIN + "/file/"):
            (self.pdf if tag == "meta" else self.files).append(link)
            if tag == "a":
                self.current = link

    def handle_endtag(self, tag):
        if tag == "a":
            self.current = None

    def handle_data(self, t):
        if self.current and re.match(r"^\s*(?:hrvatski|Croatian)\s+pdf\b", t, re.I):
            self.croatian.add(self.current)


def single_pdf(data):
    parser = Article()
    parser.feed(data.decode("utf8", "replace"))
    links = set(parser.pdf or parser.files)
    if len(links) == 1:
        return next(iter(links))
    # For multilingual papers only use the explicitly labelled Croatian edition.
    croatian = parser.croatian & links
    return next(iter(croatian)) if len(croatian) == 1 else None


class Pause(Exception):
    pass


class Reader:
    def __init__(self, root):
        self.root = root
        self.items = load(root / "downloads.json")
        self.next = 0
        self.total = 0
        self.requests = 0

    def fetch(self, url):
        import requests

        key = trusted(url)
        if not key:
            raise ValueError("unsupported URL")
        if key in self.items:
            record = self.items[key]
            if (
                record.get("url") != trusted(record.get("url"))
                or record.get("file") != digest(key.encode()) + ".bin"
            ):
                raise ValueError("invalid cache")
            path = self.root / record["file"]
            if path.is_symlink() or path.stat().st_size > MAX_BYTES:
                raise ValueError("invalid cache file")
            data = path.read_bytes()
            if digest(data) != record["sha256"]:
                raise ValueError("cache changed")
            return record, data
        target = key
        for _ in range(3):
            if self.requests >= LIMIT * 3 or self.total >= MAX_TOTAL:
                raise Pause("request or byte budget reached")
            sleep(max(0, self.next - monotonic()))
            self.next = monotonic() + 1.2
            self.requests += 1
            with requests.get(
                target,
                headers={
                    "Accept": "application/pdf,text/html",
                    "User-Agent": "Katedra-Holdout/1.0 (academic metadata and bibliography check)",
                },
                allow_redirects=False,
                timeout=(6, 15),
                stream=True,
            ) as r:
                if r.status_code in (401, 403, 418, 429, 503):
                    raise Pause("public access unavailable: HTTP " + str(r.status_code))
                if r.is_redirect:
                    loc = r.headers.get("Location", "")
                    if not loc or not trusted(urljoin(target, loc)):
                        raise ValueError("unsupported redirect")
                    target = trusted(urljoin(target, loc))
                    continue
                if r.status_code != 200:
                    raise ValueError("HTTP " + str(r.status_code))
                buf = bytearray()
                start = monotonic()
                for part in r.iter_content(65536):
                    self.total += len(part)
                    if (
                        len(buf) + len(part) > MAX_BYTES
                        or self.total > MAX_TOTAL
                        or monotonic() - start > 40
                    ):
                        raise ValueError("download limit")
                    buf.extend(part)
                data = bytes(buf)
                if data.startswith(b"%PDF-"):
                    kind = "PDF"
                elif (
                    "text/html" in r.headers.get("Content-Type", "").lower()
                    and len(data) < 3_000_000
                ):
                    if BAD.search(data[:8000].decode("utf8", "ignore")):
                        raise Pause("access challenge")
                    if "/file/" in target:
                        raise ValueError("non-PDF file response")
                    kind = "HTML"
                else:
                    raise ValueError("not an article response")
                file = digest(key.encode()) + ".bin"
                if (self.root / file).is_symlink():
                    raise ValueError("invalid cache file")
                (self.root / file).write_bytes(data)
                rec = dict(
                    file=file,
                    sha256=digest(data),
                    kind=kind,
                    status=200,
                    checkedAt=datetime.now(timezone.utc).isoformat(),
                    url=target,
                )
                self.items[key] = rec
                save(self.root / "downloads.json", self.items)
                return rec, data
        raise ValueError("redirect limit")


def main():
    import requests

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manuscripts", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--pdf-dir", type=Path)
    args = parser.parse_args()
    root = args.cache.resolve()
    root.mkdir(exist_ok=True, parents=True)
    links = inputs(args.manuscripts, args.pdf_dir, root)
    save(root / "links.json", links)
    reader = Reader(root)
    out = {}
    log = {}
    manifest = {}
    seen = {}
    for s in list(links)[:LIMIT]:
        try:
            route = trusted(s)
            if route in seen:
                doc, rec = seen[route]
            else:
                rec, data = reader.fetch(route)
                if rec["kind"] == "HTML":
                    child = single_pdf(data)
                    if child:
                        rec, data = reader.fetch(child)
                        if rec["kind"] != "PDF":
                            raise ValueError("file response not PDF")
                doc = extract(root, rec["url"], rec)
                if doc["kind"] == "HTML" and not doc["metadata"].get("citation_title"):
                    raise ValueError("missing article metadata")
                seen[route] = doc, rec
            out[s] = doc
            manifest[s] = rec
            log[s] = dict(
                kind=doc["kind"],
                url=doc["url"],
                pages=len(doc["pages"]),
                characters=len(doc["text"]),
                references=links[s],
            )
            print(s, doc["kind"], len(doc["pages"]), flush=True)
        except Pause as e:
            log[s] = {"error": str(e)}
            print(e)
            break
        except (
            requests.RequestException,
            ValueError,
            OSError,
            subprocess.SubprocessError,
        ) as e:
            log[s] = {"error": str(e)[:165]}
            print("Skipped", s, log[s], flush=True)
    save(root / "held-manifest.json", manifest)
    save(root / "results.json", log)
    save(root / "held-docs.json", out)
    print(
        "references",
        len(links),
        "snapshots",
        len(out),
        "full PDFs",
        sum(d["kind"] == "PDF" for d in out.values()),
        "requests",
        reader.requests,
    )


if __name__ == "__main__":
    main()
