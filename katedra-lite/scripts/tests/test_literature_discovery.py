import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discover_books as books
import literature_discovery as ld

src = dict(id="1", title="Političke stranke u Hrvatskoj", authors="Župan, Ana", year="2020a")
doi = "10.1000/a"
raw = dict(DOI=doi, title=[src["title"]], author=[dict(given="Ana", family="Župan")],
           issued={"date-parts": [[2020]]})
c = dict(src, authors="Ana Župan", year="2020", doi=doi, provider="crossref", work="a.json",
         url="https://doi.org/"+doi, checkedAt="2026-01-01T00:00:00Z", raw=raw)


def test_scoped_dedupe_and_ambiguous(tmp_path):
    p = tmp_path / "cat.json"
    p.write_text(json.dumps([c, c]), encoding="utf-8")
    cat = ld.Catalog([p])
    assert cat.search("a.json", src)["status"] == "matched"
    assert cat.search("b.json", src)["status"] == "not_found"
    assert cat.search("a.json", dict(src, authors=""))["status"] == "incomplete"
    p.write_text(json.dumps([c, dict(c, doi=doi+"2", url=c["url"]+"2", raw=dict(raw, DOI=doi+"2"))]), encoding="utf-8")
    assert ld.Catalog([p]).search("a.json", src)["status"] == "ambiguous"


def test_reject_conflicts_and_retractions():
    assert not ld.safe(dict(c, url="https://doi.org.evil.org/"+doi))
    assert not ld.safe(dict(c, raw=dict(raw, DOI="10.1000/b")))
    assert not ld.score(src, dict(c, raw=dict(raw, relation={"is-retracted-by": [{}]})))
    assert not ld.score(src, dict(c, authors="Ivan Knez"))
    assert not ld.score(src, dict(c, authors="Ivan Župan"))["exact"]
    assert not ld.score(src, dict(c, year="2019", raw={}))["exact"]
    assert not ld.score(src, dict(c, title="Političke stranke u Europi"))["exact"]
    assert ld.score(src, dict(c, authors="A. Župan"))["exact"]
    assert ld.score(src, dict(c, year="2019"))["exact"]
    assert ld.safe(dict(c, provider="openaire"))
    assert ld.author_score("Župan, Ana i Knez, Ivan", "Ana Župan; Ivan Knez") == 1
    assert ld.author_score("Župan, Ana i Knez, Ivan", "Ana Župan; Ivo Knez") < 1


def test_work_year_is_only_a_lead(tmp_path):
    assert "author=" in books.query(src)
    assert not books.query(dict(src, authors=""))
    data = dict(checkedAt=c["checkedAt"], docs=[dict(key="/works/OL12W", title=c["title"],
                author_name=[c["authors"]], publish_year=[2020]), dict(key="../invalid")])
    result = list(books.candidates(data, dict(src, work=c["work"])))
    p = tmp_path / "catalog.json"
    p.write_text(json.dumps(result), encoding="utf-8")
    assert len(result) == 1
    assert ld.Catalog([p]).search("a.json", src)["status"] == "review"


def test_end_to_end_preserves_existing_and_rejects_duplicates(tmp_path):
    d = tmp_path / "input"
    d.mkdir()
    p = tmp_path / "catalog.json"
    p.write_text(json.dumps([c]), encoding="utf-8")
    manuscript = d / "a.json"
    manuscript.write_text(json.dumps(dict(sources=[src, dict(src, id="2", url="existing")])), encoding="utf-8")
    rows = ld.run(d, [p], tmp_path / "output")
    assert len(rows) == 1 and rows[0]["status"] == "matched"
    assert "10.1000%2fa" in (tmp_path / "output/registry.json").read_text(encoding="utf-8")
    manuscript.write_text(json.dumps(dict(sources=[src, src])), encoding="utf-8")
    with pytest.raises(ValueError):
        ld.run(d, [p], tmp_path / "bad")


def test_recover_split_entry_only_as_lead():
    first = dict(id="1", authors="", title="", year="")
    second = dict(id="2", authors="", title="London", year="2020")
    m = dict(sources=[first, second], sections=[dict(role="literatura",
             text="Ana Župan: Političke stranke u Hrvatskoj, Nakladnik,\n\nLondon, 2020.")])
    assert books.hints(m) == {"1": dict(authors="Ana Župan", year="2020", title=src["title"])}
    second["urlOrDoi"] = "existing"
    assert books.hints(m) == {}


def test_empty_public_lookup_offline(tmp_path):
    d = tmp_path / "input"
    d.mkdir()
    (d / "a.json").write_text(json.dumps(dict(sources=[dict(src, doi=doi)])), encoding="utf-8")
    files = ld.collect(d, tmp_path / "cache")
    assert len(files) == 4 and all(json.loads(p.read_text(encoding="utf-8")) == [] for p in files)


def test_open_library_stops_at_quota(tmp_path, monkeypatch):
    from urllib.error import HTTPError
    calls = []

    def limit(req, timeout):
        calls.append(req)
        raise HTTPError(req.full_url, 429, "Stop", {"Retry-After": "100"}, None)

    monkeypatch.setattr(books, "urlopen", limit)
    d = tmp_path / "input"
    d.mkdir()
    (d / "a.json").write_text(json.dumps(dict(sources=[src, dict(src, id="2")])), encoding="utf-8")
    for _ in range(2):
        books.run(d, tmp_path / "out")
    assert len(calls) == 1
    assert all(x["status"] == "deferred" for x in json.loads((tmp_path / "out/books-log.json").read_text(encoding="utf-8")))


def test_ordered_names_suffixes_and_first_author():
    assert ld.author_score("Župan, Ana, Marić, Ivo i Horvat, Ivan", "A. Zupan; Ivo Maric; Ivan Horvat") == 1
    assert ld.author_score("Župan, Ana M.", "Ana Župan") == 1
    assert ld.author_score("Župan, Ana M.", "Ana K. Župan") < 1
    assert ld.author_score("Župan, Ana i Marić, Ivo", "Ivo Marić; Ana Župan") < 1
    assert ld.author_score("Župan, Ana i dr.", "Ana Župan; Ivo Marić", True) == 1
    assert ld.author_score("Župan, Ana et al.", "Ana Župan; Ivo Marić") < 1
    assert ld.author_score("Župan, Ana et al.", "Ana Župan", True) < 1
    assert ld.author_score("Župan, A. i sur.", "Ana Župan; Ivo Marić", True) < 1
    assert ld.author_score("Župan, Ana i dr.", "Anica Župan; Ivo Marić", True) < 1


def test_crossref_print_year_and_combined_title():
    title = "Razvoj političkih sustava"
    subtitle = "Chile 1974–1984"
    raw_edition = dict(raw, title=[title], subtitle=[subtitle], issued={"date-parts": [[2019]]},
                       **{"published-print": {"date-parts": [[2020]]}})
    edition = dict(c, year="2019", raw=raw_edition, title=title)
    cited = dict(src, title=title + ": Chile 1974-84")
    assert ld.score(cited, edition)["exact"]
    assert ld.score(dict(cited, title=title + ": Chile 1974-85"), edition) is None
    assert ld.score(dict(cited, year="2021"), edition) is None
    assert ld.title_key("U.S. <i>culture</i> &amp; arts") == ld.title_key("US culture & arts")


def test_work_leads_do_not_compete_but_another_doi_does(tmp_path):
    p = tmp_path / "catalog.json"
    book = dict(c, provider="openlibrary", doi="", url="https://openlibrary.org/works/OL1W")
    other = dict(c, provider="openalex", doi="10.1000/b", url="https://openalex.org/W123")
    for rows, expected in (([c, book], "matched"), ([book], "review"), ([c, other, book], "ambiguous"),
                           ([c, dict(other, doi=doi.upper())], "matched")):
        p.write_text(json.dumps(rows), encoding="utf-8")
        result = ld.Catalog([p]).search("a.json", src)
        assert result["status"] == expected
        if expected != "matched":
            assert result["reason"] in ("multiple_identities", "registry_required")
    assert ld.Catalog([p]).search("a.json", dict(src, authors=""))["reason"] == "missing_metadata"


def test_public_second_pass_obeys_pause_and_uses_extra(tmp_path, monkeypatch):
    import corroborate_doi
    d = tmp_path / "input"
    d.mkdir()
    (d / "a.json").write_text(json.dumps(dict(sources=[src])), encoding="utf-8")
    p = tmp_path / "crossref.json"
    p.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(ld, "collect", lambda *args: [p])
    calls = []

    def corroborate(rows, existing, cache, out):
        calls.append(rows[0]["status"])
        out.write_text(json.dumps([c]), encoding="utf-8")

    monkeypatch.setattr(corroborate_doi, "corroborate", corroborate)
    throttle = tmp_path / "crossref-cache" / "retry-after.json"
    throttle.parent.mkdir()
    throttle.write_text(json.dumps({"until": ld.time.time()+100}), encoding="utf-8")
    assert ld.public_catalogs(d, [], tmp_path) == [p]
    assert not calls
    throttle.write_text(json.dumps({"until": 0}), encoding="utf-8")
    files = ld.public_catalogs(d, [], tmp_path)
    assert calls == ["not_found"]
    assert ld.run(d, files, tmp_path / "out")[0]["status"] == "matched"


def test_issue_coordinates_never_replace_identity(tmp_path):
    record = dict(raw, page="23-48", volume="15", **{"container-title":["Journal of Politics"]})
    manuscript = dict(src, authors="Župan, Iva", venue="Journal of Politics 15(1): 23–48.")
    p = tmp_path / "c.json"
    p.write_text(json.dumps([dict(c, raw=record)]), encoding="utf-8")
    row = ld.Catalog([p]).search("a.json", manuscript)
    assert row["status"] == "review"
    assert row["candidates"][0]["issueEvidence"]["volume"]=="15"
    assert ld.issue_evidence(manuscript, dict(record,volume="5")) is None
    assert ld.issue_evidence(manuscript, dict(record,page="23-4")) is None


def test_compare_cohort_cannot_count_prior_links_or_new_candidates():
    from review_report import compare_discovery
    row = dict(src, work="a.json", candidates=[c])
    old = [dict(name="a.json", discovery=[dict(id="1",status="unresolved")])]
    new = [dict(name="a.json", discovery=[dict(id="1",status="linked",doi=doi)])]
    assert len(compare_discovery(new,[row],old,[row]))==1
    assert compare_discovery(new,[row],new,[row])==[]
    assert compare_discovery(new,[row],old,[dict(row,candidates=[])])==[]
    for rows in ([row,row],[],[dict(row, year="2014")]):
        with pytest.raises(ValueError):
            compare_discovery(new,rows,old,[row])


def test_unlinked_pdf_is_review_only(tmp_path):
    import hashlib
    from review_report import review_candidate_documents
    (tmp_path/"a.json").write_text(json.dumps({"sources":[src]}), encoding="utf-8")
    row = dict(src, work="a.json", candidates=[c])
    old = [dict(name="a.json", discovery=[dict(id="1",status="unresolved")])]
    doc = dict(url="https://example.org/a.pdf", kind="PDF", text="A", pages=["A"], title="A",
               sha256="d"*64, metadata={}, checkedAt=c["checkedAt"],textSha256=hashlib.sha256(b"A").hexdigest())
    results = list(review_candidate_documents(old,[row],{c["url"]:doc},tmp_path))
    assert len(results)==1 and results[0][3]==doi
    assert old[0]["discovery"][0]["status"]=="unresolved"
    doc["pages"]=["B"]
    assert not list(review_candidate_documents(old,[row],{c["url"]:doc},tmp_path))
