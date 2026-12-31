"""Public OA retrieval only. Run without external requests."""
from pathlib import Path
import json
import sys
from unittest.mock import patch
from urllib.error import HTTPError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import oa_documents as oa


D = "10.1234/abc"
PUB = "https://link.springer.com/article/"+D
PDF = "https://link.springer.com/content/pdf/"+D+".pdf"
OA = dict(DOI=D, resource={"primary": {"URL": PUB}}, title=["Politics of cooperation"],
          link=[{"URL": PDF, "content-type": "application/pdf"}],
          license=[{"URL": "https://creativecommons.org/licenses/by/4.0/"}])


def test_doi_scope_and_registry_variants(tmp_path):
    folder = tmp_path / "linked"
    folder.mkdir()
    oa.save(folder/"a.json", {"sources": [{"urlOrDoi": "https://doi.org/10.1234/ABC"}, {"doi": D},
                                           {"url": "https://example.com/"+D}]})
    oa.save(tmp_path/"discovery.json", [{"candidates": [{"doi": "10.1111/city"}, {"doi": "10.1111/a#b"}]}])
    assert oa.identifiers(folder, tmp_path/"discovery.json") == [D, "10.1111/city"]
    oa.save(tmp_path/"registry.json", {"https://api.crossref.org/works/"+D: {"body": {"message": {"DOI": D}}}})
    oa.save(tmp_path/"raw.json", [{"raw": OA}])
    for order in [["registry.json", "raw.json"], ["raw.json", "registry.json"]]:
        assert oa.registry([tmp_path/f for f in order]) == {D: OA}


@pytest.mark.parametrize("url", [
    "https://127.0.0.1/x", "https://link.springer.com@evil.example/a",
    "https://link.springer.com.example.org/file", "file:///tmp/file", "https://link.springer.com:4040/a",
    "http://link.springer.com/file", "https://link.springer.com/a#b", "https://user:pw@link.springer.com/a",
    "https://link.springer.com/\n", "https://link.springer.com\\@127.0.0.1/a",
])
def test_url_guards(tmp_path, url):
    with patch.object(oa, "build_opener", side_effect=AssertionError):
        assert oa.Reader(tmp_path, False).get(url) is None


def test_access_limit_stops_host_across_runs(tmp_path):
    with patch.object(oa, "build_opener") as opener:
        opener.return_value.open.side_effect = HTTPError(PUB, 429, "Quota", {"Retry-After": "1000"}, None)
        assert not oa.Reader(tmp_path, False).get(PUB)
        assert not oa.Reader(tmp_path, False).get(PDF)
        opener.assert_called_once()
    assert oa.load(tmp_path/"oa-requests.json")[PUB]["retryAfter"] == "1000"


def test_rejects_redirect_to_unknown_host(tmp_path):
    with patch.object(oa, "build_opener") as opener:
        opener.return_value.open.side_effect = HTTPError(PUB, 302, "Moved", {"Location": "https://127.0.0.1/"}, None)
        assert not oa.Reader(tmp_path, False).get(PUB)
        opener.assert_called_once()


def test_locations_require_open_license_or_public_journal():
    assert list(oa.locations(OA, None)) == [PDF, PUB]
    assert not list(oa.locations(OA | {"license": [{"URL": "https://creativecommons.org.fake/licenses/"}]}, None))
    journal = "https://hrcak.srce.hr/100"
    assert list(oa.locations({"resource": {"primary": {"URL": journal}}}, None)) == [journal]


def test_pmc_requires_exact_doi_oa_pdf(tmp_path):
    reader = oa.Reader(tmp_path, True)
    row = dict(doi=D, isOpenAccess="Y", hasPDF="Y", pmcid="PMC234")
    for change in ({"doi": "10.1111/wrong"}, {"isOpenAccess": "N"}, {"hasPDF": "N"}, {"pmcid": "PMC123&x=3"}, {}):
        body = json.dumps({"resultList": {"result": [row | change]}}).encode()
        with patch.object(reader, "get", return_value=({}, body)):
            result = oa.lookup([D], reader, {D: OA})
        assert result == ({} if change else {D: "https://europepmc.org/api/getPdf?pmcid=PMC234"})


def test_pdf_and_html_are_candidates_only():
    doc = dict(kind="PDF", pages=["a", "b"], metadata={}, text=D+"\n"+"text "*800)
    assert oa.fulltext(doc, D, OA)
    assert not oa.fulltext(doc | {"text": "Other title "+"text "*800}, D, OA)
    assert not oa.fulltext(doc | {"text": "10.1111/wrong Politics of cooperation "+"text "*800}, D, OA)
    assert not oa.fulltext(doc | {"text": D+"\nshort"}, D, OA)
    assert not oa.fulltext(doc | {"metadata": {"citation_doi": "10.1111/wrong"}}, D, OA)
    landing = doc | dict(kind="HTML", metadata={"citation_doi": D}, text=D+"\n"+"cited "*2200+"\nReferences\n")
    assert not oa.fulltext(landing, D, OA)
    article = landing | {"text": "Introduction\n"+landing["text"]}
    assert oa.fulltext(article, D, OA)
    assert not oa.fulltext(article | {"text": article["text"]+"Subscribe to read"}, D, OA)


def test_offline_hash_mismatch(tmp_path):
    reader = oa.Reader(tmp_path, True)
    with patch.object(oa, "build_opener", side_effect=AssertionError):
        assert not reader.get(PUB)
        file = reader.cache / (oa.digest(PUB.encode())+".bin")
        reader.records[PUB] = dict(status=200, sha256=oa.digest(b"original"), url=PUB,
                                   host="link.springer.com", file=file.name)
        file.write_bytes(b"changed")
        assert not reader.get(PUB)
        file.write_bytes(b"original")
        assert reader.get(PUB)[1] == b"original"


def test_offline_manuscript_keeps_actual_evidence_url(tmp_path):
    folder = tmp_path / "input"
    folder.mkdir()
    oa.save(folder/"test.json", {"sources": [{"urlOrDoi": D}]})
    oa.save(tmp_path/"raw.json", [{"raw": OA}])
    out = tmp_path / "out"
    reader = oa.Reader(out, True)
    page = reader.cache / (oa.digest(PUB.encode())+".bin")
    html = ('<html><title>Politics of cooperation</title><meta name="citation_doi" content="'+D+'">'
            '<h1>'+D+'</h1><h2>Introduction</h2><p>'+"content "*2000+'</p><h2>References</h2></html>')
    page.write_text(html, encoding="utf-8")
    oa.save(reader.log, {PUB: dict(url=PUB, host="link.springer.com", file=page.name,
                                    status=200, sha256=oa.digest(page.read_bytes()), kind="HTML",
                                    checkedAt="2026-02-01T00:00:00Z")})
    with patch.object(oa, "build_opener", side_effect=AssertionError):
        docs = oa.collect(folder, None, [tmp_path/"raw.json"], out, offline=True)
        doc = docs["https://doi.org/"+D]
        assert doc["url"] == doc["evidenceUrl"] == PUB
        assert doc["textSha256"] == oa.digest(doc["text"].encode())
        assert doc["pages"] == []
        assert "verified" not in doc
        page.write_text("changed", encoding="utf-8")
        assert not oa.collect(folder, None, [tmp_path/"raw.json"], out, offline=True)
        assert not oa.load(out/"oa-docs.json")


def test_reuse_rejects_modified_pdf(tmp_path):
    reader = oa.Reader(tmp_path, True)
    record = dict(url=PDF, sha256=oa.digest(b"original"), checkedAt="2023-02-01T04:05:06Z")
    path = reader.cache / (record["sha256"]+".bin")
    path.write_bytes(b"edited")
    assert not oa.reused(reader, D, OA, record)
    with patch.object(oa, "extract", side_effect=AssertionError):
        assert not oa.reused(reader, D, OA, record | {"url": "https://evil.example/1"})
        assert not oa.reused(reader, D, OA, record | {"sha256": "../other"})


def test_public_metadata_reused_by_doi_even_if_run_order_changes(tmp_path):
    reader = oa.Reader(tmp_path, True)
    ids = ["10.1111/example", D]
    for provider in ("pmc", "crossref"):
        _, url = next(oa.batches(ids, provider))
        reader.records[url] = {"status": 200, "kind": "JSON"}
        assert list(oa.requests_for([D], provider, reader)) == [({D}, url)]
