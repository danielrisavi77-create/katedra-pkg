"""Export local Hrčak and Dabar catalogue candidates. No network or verification.

Example:
  python scripts/discover_local.py --hrcak hrcak-index.json.gz --mods mods-dir \
    --hrcak-cache articles/downloads.json --out candidates.json

Hrčak input comes from Katedra's hrcak-harvest.mjs (completed index or its
checkpoint). Hrčak metadata attribution: https://hrcak.srce.hr/ (Srce).
For a checkpoint, checkedAt is the timestamp at which that cache was saved.
MODS input is an OAI-PMH ListRecords page or directory of XML pages.
Translation titles are separate candidates for the same URL, never extra works.
"""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import xml.etree.ElementTree as ET


def clean(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def timestamp(value):
    try:
        dt = datetime.fromisoformat(clean(value).replace("Z", "+00:00"))
    except ValueError:
        return ""
    return dt.astimezone(timezone.utc).isoformat() if dt.tzinfo else ""


def doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", clean(value), flags=re.I)
    return value.lower() if re.fullmatch(r'10\.\d{4,9}/[^\s"<>]+', value) else ""


def name(value):
    parts = clean(value).split(",")
    if len(parts) == 2 and all(clean(v) for v in parts):
        return clean(parts[1]+" "+parts[0])
    return clean(value)


def candidate(title, authors, year, url, identifier, provider, checked):
    if (clean(title) and authors and all(authors) and checked
            and re.fullmatch(r"(?:1[5-9]|20)[0-9]{2}", year)):
        return dict(title=clean(title), authors="; ".join(authors), year=year, url=url,
                    doi=doi(identifier), provider=provider, checkedAt=checked)


def hrcak_index(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as file:
        data = json.load(file)
    records = data["records"]
    if isinstance(records, dict) and "current" in data and "done" in data:
        checked = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
        records = records.values()
    elif isinstance(records, list) and data.get("version") == 1:
        checked = timestamp(data.get("harvestedAt"))
    else:
        raise ValueError(f"Unknown Hrčak index layout: {path}")
    if not checked:
        raise ValueError(f"Missing Hrčak harvest date: {path}")
    for row in records:
        url = re.fullmatch(r"https?://hrcak\.srce\.hr/([1-9][0-9]*)", clean(row.get("url")))
        if not url or url[1] != str(row.get("id")) or not isinstance(row.get("authors"), list):
            continue
        for key in ("title", "titleAlt"):
            item = candidate(row.get(key), [name(v) for v in row["authors"]], str(row.get("year")),
                            "https://hrcak.srce.hr/"+url[1], row.get("doi"), "hrcak", checked)
            if item and row.get("journalName"):
                item.update(journal=clean(row["journalName"]), issue=clean(row.get("issue")))
            yield item


class CitationMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            a = dict(attrs)
            key = clean(a.get("name")).lower()
            if key.startswith("citation_"):
                self.fields.setdefault(key, []).append(clean(a.get("content")))


def hrcak_cache(manifest):
    """Reuse only hash-matching local pages from hrcak_documents.py."""
    for url, row in json.loads(manifest.read_text(encoding="utf-8")).items():
        if (row.get("kind") != "HTML" or row.get("status") != 200 or row.get("url") != url
                or not re.fullmatch(r"https://hrcak\.srce\.hr/[1-9][0-9]*", url)):
            continue
        basename = Path(clean(row.get("file"))).name
        if not re.fullmatch(r"[a-f0-9]{64}\.bin", basename):
            continue
        path = manifest.parent / basename
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row.get("sha256"):
            continue
        parser = CitationMeta()
        parser.feed(data.decode("utf-8"))
        fields = parser.fields
        titles, dates = fields.get("citation_title", []), fields.get("citation_publication_date", [])
        if len(titles) != 1 or len(dates) != 1:
            continue
        authors = [name(v) for v in fields.get("citation_author", [])]
        yield candidate(titles[0], authors, dates[0].split("/")[0].split("-")[0], url,
                        fields.get("citation_doi", [""])[0], "hrcak", timestamp(row.get("checkedAt")))


NS = {"o": "http://www.openarchives.org/OAI/2.0/", "m": "http://www.loc.gov/mods/v3"}


def mods_authors(record):
    for person in record.findall("m:name", NS):
        if not any(clean(role.text).lower() in {"author", "aut", "autor"} or
                   role.get("valueURI", "").endswith("/relators/aut")
                   for role in person.findall("m:role/m:roleTerm", NS)):
            continue
        parts = person.findall("m:namePart", NS)
        if person.get("type") == "personal" and any(p.get("type") == "family" for p in parts):
            yield clean(" ".join(clean(p.text) for kind in ("given", "family")
                                 for p in parts if p.get("type") == kind))
        else:
            yield name(" ".join(clean(p.text) for p in parts))


def mods_page(path):
    raw = path.read_bytes()
    if b"<!DOCTYPE" in raw.upper():
        raise ValueError(f"Unexpected DTD: {path}")
    root = ET.fromstring(raw)
    checked = timestamp(root.findtext("o:responseDate", namespaces=NS))
    if not checked or root.find("o:ListRecords", NS) is None:
        raise ValueError(f"Expected OAI-PMH ListRecords with responseDate: {path}")
    for row in root.findall("o:ListRecords/o:record", NS):
        header = row.find("o:header", NS)
        if header is None or header.get("status") == "deleted":
            continue
        for record in row.findall("o:metadata/m:modsCollection/m:mods[@ID='master']", NS):
            urn = clean(record.findtext("m:identifier[@type='urn']", namespaces=NS))
            if not re.fullmatch(r"urn:nbn:hr:[0-9]+:[0-9]+", urn):
                continue
            url = "https://urn.nsk.hr/"+urn
            links = record.findall("m:location/m:url[@displayLabel='URN:NBN']", NS)
            if any(clean(link.text) != url for link in links):
                continue
            authors = list(mods_authors(record))
            dates = record.findall("m:originInfo/m:dateOther[@type='defended']", NS)
            if not dates:
                dates = record.findall("m:originInfo/m:dateIssued", NS)
            years = {clean(v.text).split("-")[0] for v in dates}
            if len(years) != 1:
                continue
            identifier = record.findtext("m:identifier[@type='doi']", namespaces=NS)
            for info in record.findall("m:titleInfo", NS):
                if info.get("usage") != "primary" and info.get("type") not in {"alternative", "translated"}:
                    continue
                title = clean(info.findtext("m:title", namespaces=NS))
                subtitle = clean(info.findtext("m:subTitle", namespaces=NS))
                if title:
                    yield candidate(title+(": "+subtitle if subtitle else ""), authors, next(iter(years)),
                                    url, identifier, "dabar", checked)


def collect(indexes=(), directories=(), caches=()):
    pages = [p for d in directories for p in (sorted(d.glob("*.xml")) if d.is_dir() else [d])]
    chosen = {}
    for inputs, read in ((indexes, hrcak_index), (pages, mods_page), (caches, hrcak_cache)):
        for path in inputs:
            for row in read(path):
                if row:
                    key = (row["url"], row["title"].casefold())
                    if key not in chosen or chosen[key]["checkedAt"] < row["checkedAt"]:
                        chosen[key] = row
    return [chosen[k] for k in sorted(chosen)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("--hrcak", "--mods", "--hrcak-cache"):
        parser.add_argument(key, action="append", type=Path, default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = collect(args.hrcak, args.mods, args.hrcak_cache)
    if not rows:
        parser.error("No valid local catalogue records")
    with NamedTemporaryFile("w", dir=args.out.parent, delete=False, encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
        f.write("\n")
    Path(f.name).replace(args.out)
    for provider in ("hrcak", "dabar"):
        urls = [row["url"] for row in rows if row["provider"] == provider]
        print(provider, len(set(urls)), "URLs,", len(urls), "candidate titles")


if __name__ == "__main__":
    main()
