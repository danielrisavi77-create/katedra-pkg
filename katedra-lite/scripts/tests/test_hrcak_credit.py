from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hrcak_credit import annotate, document_credit


ROW = {"title": "Odnos društva i politike", "authors": "Ivana Petrović; Ante Maatković",
       "url": "https://hrcak.srce.hr/111", "provider": "hrcak"}
HEADER = "ODNOS DRUŠTVA I POLITIKE\n    Ivana Petrović*\nSveučilište u Zagrebu\n    Ante Matković\nSažetak ..."


def snapshot(header=HEADER):
    text = header+"\fBibliography"
    return dict(pages=text.split("\f"), text=text, textSha256=sha256(text.encode()).hexdigest(),
                sha256="d"*64, landingPage=ROW["url"], url="https://hrcak.srce.hr/file/123",
                evidenceUrl="https://hrcak.srce.hr/file/123", kind="PDF")


def test_separate_proof_retains_catalogue_names_and_verbatim_physical_excerpts():
    doc = snapshot()
    row, = annotate([ROW], {ROW["url"]: doc})
    assert row["authors"] == ROW["authors"]
    assert row["documentAuthors"] == "Ivana Petrović; Ante Matković"
    assert row["documentAuthorProof"] == dict(page=1, excerpts=["Ivana Petrović", "Ante Matković"],
                                               url=doc["url"], sha256=doc["sha256"],
                                               textSha256=doc["textSha256"])
    assert "documentAuthors" not in ROW
    assert annotate([row], {}) == [ROW]


def test_binds_first_page_content_and_pdf_origin():
    doc = snapshot()
    for mutation in ({"pages": [HEADER]}, {"textSha256": "0"*64}, {"text": "fake"},
                     {"landingPage": ROW["url"]+"9"}, {"url": doc["url"]+"8"}, {"kind": "HTML"}):
        assert not document_credit(ROW, doc | mutation)
    for page in ("Sažetak\n"+HEADER, HEADER.replace("politike".upper(), "DRŽAVE"),
                 HEADER.replace("Ante Matković", "O toj temi piše Ante Matković."),
                 HEADER.replace("Ante Matković", "Ante Malović"), HEADER.replace("Ivana", "Ivan")):
        assert not document_credit(ROW, snapshot(page))


def test_single_near_match_is_insufficient():
    assert not document_credit(ROW | {"authors": "Ante Maatković"}, snapshot())
    assert document_credit(ROW | {"authors": "Ante Matković"}, snapshot())


def test_academic_degree_does_not_replace_literal_credit():
    row = ROW | {"authors": "Ivana Petrović"}
    page = "Odnos društva i politike\nDr. sc. Ivana Petrović, redovita profesorica\nSažetak"
    proof = document_credit(row, snapshot(page))
    assert proof["documentAuthorProof"]["excerpts"] == ["Ivana Petrović"]
    assert not document_credit(row, snapshot(page.replace("Dr. sc.", "Citirana je dr. sc.")))


def test_repeated_correspondence_name_keeps_first_reading():
    row = ROW | {"authors": "Ivana Petrović"}
    header = "Odnos društva i politike\nIvana PETROVIĆ\nIvana Petrović, Sveučilište"
    assert document_credit(row, snapshot(header))["documentAuthors"] == "Ivana PETROVIĆ"
    assert not document_credit(row, snapshot(header.replace("Petrović,", "Petrovičć,")))
