import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reconcile_references as rr

source = dict(title="Studentska participacija i povjerenje u lokalne institucije 2020.",
              authors="Marić, Ivna", year="2021a", venue="Javna uprava 18(2): 101–120.")
article = dict(type="journal-article", DOI="10.1234/Example", volume="18", issue="2", page="101-120",
               title=[source["title"]], author=[dict(given="Ivana", family="Maric")],
               issued={"date-parts": [[2021]]}, **{"container-title": ["Javna uprava"]})


def records(*items):
    return {"https://api.crossref.org/works/" + rr.quote(m["DOI"], safe="").lower():
            dict(checkedAt="2026-01-01T12:00:00Z", body=dict(message=m)) for m in items}


def evaluate(s=source, *articles):
    return rr.evaluate(s, rr.index_registry(records(*(articles or [article]))))


def test_unique_and_embedded_journal():
    reason, proposal = evaluate()
    assert reason == "unique_journal" and proposal["authors"] == "Ivana Maric"
    assert proposal["year"] == "2021a" and proposal["venue"] == "Javna uprava 18(2): 101-120"
    assert evaluate(dict(source, title=source["title"]+" "+source["venue"], venue=""))[1] == proposal
    assert evaluate(source, article, dict(article, DOI="10.1234/b")) == ("conflicting_dois", None)
    assert source["authors"] == "Marić, Ivna"


@pytest.mark.parametrize("changes", [
    dict(venue="Javna uprava 18(2): 101."), dict(venue="Javna uprava 18(2): 101-121."),
    dict(venue="Javna uprava 18(3): 101-120."), dict(venue="Javna uprava 19(2): 101-120."),
    dict(venue="Javno pravo 18(2): 101-120."), dict(authors="Horvat, Ivana"),
    dict(authors="Marić, Marko"), dict(year="2020"), dict(title=source["title"].replace("2020", "2019")),
])
def test_conflicting_original(changes):
    assert evaluate(dict(source, **changes))[1] is None


@pytest.mark.parametrize("changes", [
    dict(relation={"is-retracted-by": [{}]}), dict(issued={}), dict(author=[]), dict(type="book-chapter"),
    dict(title=["Drugi članak"]), dict(DOI="bad"), dict(volume=""), dict(page="101"),
])
def test_conflicting_record(changes):
    assert evaluate(source, dict(article, **changes))[1] is None


def test_report_preserves_scope(tmp_path):
    folder = tmp_path / "sources"
    folder.mkdir()
    original = [dict(source, id=str(i)) for i in range(3)]
    (folder / "test.json").write_text(json.dumps(dict(sources=original)), encoding="utf-8")
    discovery, reg, out = [tmp_path / (name+".json") for name in ("disc", "reg", "result")]
    rows = [dict(s, work="test.json", status="review", candidates=[dict(title="Lead")]) for s in original]
    rows[1]["title"] = "Outdated"
    discovery.write_text(json.dumps(rows), encoding="utf-8")
    reg.write_text(json.dumps(records(article)), encoding="utf-8")
    selected = tmp_path / "review.csv"
    selected.write_text("a;b;c;d;e;f;g\ntest;0;;;;;\ntest;1;;;;;\ntest;2;;;;;existing\n", encoding="utf-8")
    output = rr.run(folder, discovery, reg, out, rr.selection(selected))
    assert [r["reason"] for r in output] == ["unique_journal", "stale"]
    assert len(out.with_suffix(".csv").read_text(encoding="utf-8").splitlines()) == 3


def test_article_number_must_be_explicit_and_unambiguous():
    s = dict(source, authors="Marić, Ivana", venue="Javna uprava 18:44.")
    m = {**article, "page": "", "article-number": "44", "ISSN": ["1234-5678"]}
    assert evaluate(s, m)[0] == "unique_locator"
    for change in ({"article-number": "45"}, {"ISSN": []}, {"page": "45-55"}, {"issued": {}}):
        assert evaluate(s, {**m, **change})[1] is None
    assert evaluate(s, m, dict(m, DOI="10.1234/other"))[0] == "conflicting_dois"


def test_chapter_requires_container_pages_publisher_and_author():
    s = dict(source, authors="Marić, Ivana", venue="U: Zbornik društvenih istraživanja (str. 101–120). Zagreb: Akademska naklada.")
    m = {**article, "type": "book-chapter", "ISBN": ["9780000000002"],
         "container-title": ["Zbornik društvenih istraživanja"], "publisher": "Akademska naklada"}
    assert evaluate(s, m)[0] == "unique_chapter"
    for change in ({"publisher": "Druga naklada"}, {"page": "101-121"}, {"ISBN": []},
                   {"container-title": ["Druga istraživanja"]}):
        assert evaluate(s, {**m, **change})[1] is None
    assert evaluate(dict(s, authors="Marić, I."), m)[1] is None


def test_numbered_report_needs_publisher_series_and_matching_resource():
    s = dict(source, authors="Marić, Ivana", title=source["title"]+" (ABC Working Paper 12345)",
             venue="London: Academic Book Consortium.")
    m = dict(article, type="report", DOI="10.1234/w12345", publisher="Academic Book Consortium",
             resource={"primary": {"URL": "https://example.org/papers/w12345.pdf"}})
    assert evaluate(s, m)[0] == "unique_report"
    assert evaluate(s, dict(m, DOI="10.1234/w12346"))[1] is None
    assert evaluate(s, dict(m, resource={}))[1] is None
    assert evaluate(dict(s, title=s["title"].replace("ABC", "DEF")), m)[1] is None


def test_book_must_have_exact_publisher_title_author_and_unique_identifier():
    s = dict(source, authors="Marić, Ivana", venue="Zagreb: Akademska naklada.")
    m = dict(article, type="monograph", publisher="Akademska naklada", ISBN=["9780000000002"])
    assert evaluate(s, m)[0] == "unique_book"
    assert evaluate(s, dict(m, publisher="Naklada"))[1] is None
    assert evaluate(s, m, dict(m, DOI="10.1234/second"))[1] is None
