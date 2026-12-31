from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import open_fulltext as ft

TITLE = "Research into local administration"
DOI = "10.1000/a"
URL = "https://eprints.lse.ac.uk/44/full.pdf"


def paper(text):
    return dict(kind="PDF", pages=text.split("\f"), url=URL, text=text,
                textSha256=ft.digest(text.encode()), sha256="d"*64)


def test_open_access_applies_to_individual_instance_only():
    child = dict(accessright={"@classid": "OPEN"}, url={"$": URL})
    row = dict(pid={"@classid": "doi", "$": DOI}, title={"@classid": "main title", "$": TITLE},
               children=dict(instance=child))
    payload = {"response": {"results": {"result": {"metadata": {"oaf:entity": {"oaf:result": row}}}}}}
    assert list(ft.locations(payload, [DOI])) == [(DOI, TITLE, URL)]
    assert not list(ft.locations(payload, ["10.1000/other"]))
    child["accessright"]["@classid"] = "CLOSED"
    assert not list(ft.locations(payload, [DOI]))
    child["accessright"]["@classid"] = "OPEN"
    child["pid"] = {"@classid": "doi", "$": "10.1000/wrong"}
    assert not list(ft.locations(payload, [DOI]))


def test_rejects_mismatched_title_pages_hash_and_printed_doi():
    text = TITLE+"\f"+"Research evidence "*100
    key = "https://doi.org/"+DOI
    doc = paper(text)
    result = ft.bind(key, TITLE, doc, TITLE)
    assert result["evidenceUrl"] == URL and result["openEvidence"]["via"] == "openaire-open"
    for other in (paper("10.1000/other "+text), paper(text.replace(TITLE, "different article")),
                  doc | {"textSha256": "f"*64}, doc | {"pages": [text]}):
        assert not ft.bind(key, TITLE, other, TITLE)
    assert not ft.bind(key, TITLE, doc, "Other paper")


def test_offline_cache_rejects_modified_file_and_never_uses_network(tmp_path):
    c = ft.Cache(tmp_path, True)
    with patch.object(ft, "build_opener", side_effect=AssertionError):
        assert c.get(URL, ft.OA)["error"] == "offline-or-paused"
        key = ft.digest(URL.encode())
        (c.root/(key+".bin")).write_bytes(b"edited")
        ft.write(c.root/(key+".json"), dict(url=URL, status=200, file=key+".bin", sha256="d"*64))
        assert c.get(URL, ft.OA)["error"] == "cache-integrity"


def test_rejects_teasers_and_off_domain_inputs():
    key = "https://www.gov.example/path/page"
    for u in (key, URL+"?download=1", URL.replace("lse.ac.uk", "lse.ac.uk.evil"), "https://127.0.0.1/paper.pdf"):
        assert not ft.safe(u, ft.OA)
    key = "https://www.cfr.org/full/research-article"
    text = ("Research evidence "*70+"\n")*5+"This article is for subscribers only."
    assert not ft.bind(key, TITLE, paper(text) | dict(url=key, title=TITLE, kind="HTML", pages=[]))


def test_archive_cover_preserves_issue_and_line_breaks():
    url = 'https://repositorio.cepal.org/server/api/core/bitstreams/80fa261a-ef10-4f57-88d9-3780f8e77f45/content'
    title = 'Reform to health system financing in Chile (CEPAL Review 69)'
    cover = 'CEPAL REVIEW 69 185\nReforms to health system financing in Chile'
    assert ft.archive_cover(url, title, cover)
    assert not ft.archive_cover(url, title, cover.replace('69','68'))
    assert not ft.archive_cover(url, title, cover.replace('Chile','Peru'))
    assert ft.archive_cover('https://aei.pitt.edu/197/1/a.pdf', TITLE, TITLE.replace('admin', 'ad-\nmin'))
