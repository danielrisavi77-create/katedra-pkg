"""Offline publication identity. All examples are synthetic."""
from pathlib import Path
import hashlib
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalog_identity import catalog_identity

URL = "https://library.example/publication"
SOURCE = dict(title="Regions: The local dimension", authors="Horvat, Ana", year="2015", urlOrDoi=URL)
ENTRY = "\n".join(["citation_title: Regions: Local dimension", "citation_author: Horvat, Ana",
                   "citation_publication_date: 2015", "citation_pdf_url: " + URL])


def _stamp(text):
    return dict(text=text, sha256="a" * 64, textSha256=hashlib.sha256(text.encode()).hexdigest())


def _copy(text=SOURCE["title"] + "\nAna Horvat", catalog=ENTRY, link=URL + "/catalog"):
    return dict(**_stamp(text), url=URL, kind="PDF", metadata=dict(catalog=dict(**_stamp(catalog), url=link)))


def test_pdf_and_catalog():
    assert catalog_identity(SOURCE, _copy())
    assert not catalog_identity(SOURCE, _copy("Different paper\nAna Horvat"))
    assert not catalog_identity(SOURCE, _copy(catalog=ENTRY + "2"))
    assert not catalog_identity(SOURCE, _copy(link="https://other.example/catalog"))
    assert not catalog_identity(SOURCE, _copy(catalog=ENTRY + "\ncitation_author: Ivan Novak"))
    assert not catalog_identity(dict(SOURCE, authors="Horvat, Iva"), _copy())
    assert not catalog_identity(dict(SOURCE, year="2014"), _copy())
    doc = _copy()
    doc["metadata"]["catalog"]["text"] += "!"
    assert not catalog_identity(SOURCE, doc)


def test_accepted_copy():
    cited = dict(SOURCE, title="Regions. Civic Studies 2 (1), 3–8. Prihvaćeni rukopis")
    head = "Version: Accepted (Refereed) Citation: Horvat, A. (2015) Regions – Civic Studies 2(1), pp.3–8 © 2015"
    cat = "\n".join(["DC.title: Regions", "DC.creator: Horvat, Ana", "DC.date: 2015", "DC.identifier: " + URL,
                     "DC.identifier: Horvat, Ana (2015) Regions. Civic Studies 2 (1), pp. 3-8. ISSN"])
    assert catalog_identity(cited, _copy(head, cat))
    assert not catalog_identity(cited, _copy(head.replace("3–8", "3–9"), cat))


def test_report_chapter():
    cited = dict(SOURCE, authors="Public Institute", title="2. Regions")
    doc = _copy("Report | July 3, 2015\nLocal issues\n2. Regions\nText",
                "RECOMMENDED CITATION\nPublic Institute, July, 2015, “Local issues”\n2. Regions...... 7")
    doc["kind"] = "HTML"
    doc["metadata"].update({"og:title": cited["title"], "og:site_name": cited["authors"],
                            "article:published_time": "2015-07-03"})
    assert catalog_identity(cited, doc)
    assert not catalog_identity(dict(cited, authors="Some Institute"), doc)


def test_same_file_ocr():
    cited = dict(SOURCE, venue="Uni Press. ISBN 978-1-4028-9462-6")
    cover = "Cover\fRegions: The local dimension\nUni Press\f" + cited["venue"] + "\n© Uni Press, April 2015"
    doc = _copy(cover, cover + "\nAcknowledgements\nThis manual was written by Ana Horvat.", URL)
    assert catalog_identity(cited, doc)
    assert not catalog_identity(dict(cited, title="Regions"), doc)
    assert not catalog_identity(dict(cited, year="2016"), doc)
    doc["metadata"]["catalog"]["sha256"] = "f" * 64
    assert not catalog_identity(cited, doc)
