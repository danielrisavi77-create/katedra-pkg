"""Offline cross-checks of title pages against trusted catalog snapshots."""
import hashlib
import re
import unicodedata
from urllib.parse import urlsplit


def _norm(s):
    t = unicodedata.normalize("NFKD", s.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", t.replace("ʿ", " ").replace("ʻ", " ")))


def _intact(item):
    text = item.get("text")
    return (isinstance(text, str) and bool(text.strip())
            and isinstance(item.get("sha256"), str) and bool(re.fullmatch(r"[a-f0-9]{64}", item["sha256"]))
            and hashlib.sha256(text.encode()).hexdigest() == item.get("textSha256"))


def _repository(text, doc, raw_title, author, year):
    title = _norm(raw_title)
    values = {}
    for line in text.splitlines():
        m = re.fullmatch(r"(citation_\w+|dc\.\w+):\s*(.+)", line, re.I)
        if not m:
            break
        values.setdefault(m[1].lower(), []).append(m[2].strip())

    def fields(a, b):
        return values.get(a, []) + values.get(b, [])

    ids = fields("citation_pdf_url", "dc.identifier")
    titles = fields("citation_title", "dc.title")
    authors = fields("citation_author", "dc.creator")
    dates = fields("citation_publication_date", "dc.date")
    if (doc["url"] not in ids or len(titles) != 1 or len(authors) != 1
            or _norm(authors[0]) != _norm(author) or dates != [year]):
        return False
    head = doc["text"][:4200]
    catalog_title = _norm(titles[0])
    if not catalog_title:
        return False
    if title.endswith(" prihvaceni rukopis"):
        def citation(t):
            return re.sub(r" pp (?=\d)", " ", _norm(t))

        short = title.removesuffix(" prihvaceni rukopis")
        expected = f"{_norm(author)} {year} {short} "
        return (short.startswith(catalog_title + " ")
                and bool(re.search(r"Version:\s*Accepted\s*\(Refereed\)", head, re.I))
                and any((citation(item) + " ").startswith(expected) for item in ids)
                and f" {year} {short} " in citation(head[:1200]))

    # Variant catalog spelling is allowed only when the actual PDF and URL match.
    def comparable(s):
        return re.sub(r"i\b", "y", _norm(re.sub(r":\s*the\s+", ": ", s, count=1, flags=re.I)))

    personal = _norm(" ".join(reversed(author.split(","))))
    return (comparable(titles[0]) == comparable(raw_title)
            and (_norm(head[:640]) + " ").startswith(title + " ")
            and any(re.sub(r" \d+$", "", _norm(line)) == personal for line in head.splitlines()))


def _report(text, doc, title, author, year):
    recommended = re.search(r'RECOMMENDED CITATION\s+([^,\n]+),\s*[A-Za-z]+,\s*(\d{4}),\s*[“"]([^”"]+)[”"]',
                            text[:1100], re.I)
    meta = doc["metadata"]
    if (not recommended or _norm(recommended[1]) != _norm(author) or recommended[2] != year
            or _norm(str(meta.get("og:site_name", ""))) != _norm(author)
            or _norm(str(meta.get("og:title", ""))) != title
            or not str(meta.get("article:published_time", "")).startswith(year + "-")):
        return False
    report_title = _norm(recommended[3])
    toc = any(_norm(re.split(r"\.{3,}", line)[0]) == title and re.search(r"\.{3,}\s*\d+\s*$", line)
              for line in text.splitlines())
    return toc and f" {year} {report_title} {title} " in _norm(doc["text"][:5000])


def _same_file_ocr(text, doc, title, author, year, venue):
    isbn = re.search(r"ISBN\s+([0-9X-]{10,18})\b", venue, re.I)
    credit = re.search(r"Acknowledgements\s+This (?:manual|book|report) was written by ([^.\n]+)\.", text, re.I)
    if not isbn or not credit or _norm(credit[1]) != _norm(" ".join(reversed(author.split(",")))):
        return False
    for t in (text, doc["text"]):
        cover = t[:2500]
        copyright_year = re.search(r"©[^\n]*?\b(\d{4})\b", cover)
        title_page = cover.split("\f")[1] if "\f" in cover else ""
        imprint = title_page.strip().split("\n")[-1].strip()
        printed_isbn = re.search(r"ISBN\s+([0-9X-]{10,18})\b", cover, re.I)
        if (not re.search("publishing|press|publisher", imprint, re.I)
                or _norm(title_page[:title_page.rfind(imprint)]) != title
                or not printed_isbn or printed_isbn[1] != isbn[1]
                or not copyright_year or copyright_year[1] != year):
            return False
    return True


def catalog_identity(source, doc) -> bool:
    """Compare a separately supplied catalog. Never use review flags from the manuscript."""
    if not isinstance(doc, dict) or not isinstance(source, dict) or not isinstance(doc.get("metadata"), dict):
        return False
    cat = doc["metadata"].get("catalog")
    raw_title = source.get("title")
    author = source.get("authors")
    year = re.fullmatch(r"(\d{4})[a-z]?", str(source.get("year", "")))
    if (not isinstance(raw_title, str) or not _norm(raw_title) or not isinstance(author, str) or not _norm(author)
            or not year or source.get("doi") or doc.get("url") != (source.get("urlOrDoi") or source.get("url"))
            or not isinstance(cat, dict) or not _intact(doc) or not _intact(cat)):
        return False
    if not all(isinstance(item.get("url"), str) for item in (doc, cat)):
        return False
    try:
        a, b = urlsplit(doc["url"]), urlsplit(cat["url"])
        if (a.scheme != "https" or b.scheme != "https" or not a.hostname
                or a.hostname != b.hostname or (a.port or 443) != (b.port or 443)
                or a.username or b.username or a.password or b.password):
            return False
    except ValueError:
        return False

    title = _norm(raw_title)
    if doc["url"] == cat["url"]:
        return (doc.get("kind") == "PDF" and cat["sha256"] == doc["sha256"]
                and _same_file_ocr(cat["text"], doc, title, author, year[1], str(source.get("venue", ""))))
    if doc.get("kind") == "HTML":
        return _report(cat["text"], doc, title, author, year[1])
    return doc.get("kind") == "PDF" and _repository(cat["text"], doc, raw_title, author, year[1])
