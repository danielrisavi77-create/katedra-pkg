from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_resolution as rr

source = dict(title="Javne politike u Europi", authors="Župan, A. M.", venue="Zagreb: Akademska naklada.", year="2019")
edition = dict(key="/books/OL123M", publish_date="2019", title=source["title"],
               works=[{"key": "/works/OL1W"}], publishers=["Akademska naklada"], by_statement="Ana Marija Župan.")
work = dict(url="https://openlibrary.org/works/OL1W", title=source["title"], authors="Ana Marija Župan",
            size=1, year="2019", entries=[edition], checkedAt="2026-03-16T00:00:00Z")


def test_initials_and_variant_publisher():
    hit = rr.edition(source, [work])
    assert hit["url"].endswith("/books/OL123M")
    assert rr.imprint("A.P.H. Pub. Corp.") == rr.imprint("APH Publishing Corporation")
    assert rr.author_match("Zupan, Ana i Kovač, Ivan", "Ana Župan and Ivan Kovač.")
    assert not rr.author_match("Župan, A. K.", "Ana Marija Župan")
    assert not rr.author_match("Župan, A. M.", "Ana Marija Župan and Ivan Kovač")


@pytest.mark.parametrize("changes", [dict(size=2), dict(year="2020"), dict(checkedAt=""),
    dict(entries=[dict(edition, key="/books/OL123M?url=evil")]),
    dict(entries=[dict(edition, by_statement="Ana Martina Novak")]),
    dict(entries=[dict(edition, publish_date="2019-2020")]),
    dict(entries=[dict(edition, publishers=["Druga naklada"])])])
def test_bad_work(changes):
    assert rr.edition(source, [dict(work, **changes)]) is None


def test_inexact_publisher_can_only_veto():
    uncertain = dict(work, entries=[dict(edition, publishers=["Akademsk naklada"])])
    assert not rr.edition(source, [uncertain])
    assert not rr.edition(source, [work, uncertain])
    assert not rr.edition(source, [work, work])


def test_registry_author_address_is_not_a_person_and_ambiguity_vetoes():
    m = {"title": [source["title"]], "type": "journal-article", "ISSN": ["1234-5678"],
         "volume": "11", "issue": "1", "page": "21-31", "container-title": ["Naše teme / Our Topics"],
         "author": [{"name": "Faculty of Law, Zagreb"}, {"given": "Ana Marija", "family": "Župan"}],
         "issued": {"date-parts": [[2019]]}}
    src = dict(source, venue="Naše teme 11(1):21-31.")
    row = dict(work="x.json", id="a", original=src)
    def registry(n):
        return {"https://api.crossref.org/works/10.1000%2f"+str(i):
                dict(checkedAt=work["checkedAt"], body=dict(message=dict(m, DOI="10.1000/"+str(i))))
                for i in range(n)}
    assert rr.run([row], registry(1), [], {})[0]["proposed"]["authors"] == "Ana Marija Župan"
    assert not rr.run([row], registry(2), [], {})
    m["relation"] = {"is-retracted-by": [{}]}
    assert not rr.run([row], registry(1), [], {})


def test_duplicate_edition_requires_shared_checked_isbn_and_unique_best_label():
    one = dict(edition, isbn_10=["0253205638"])
    two = dict(edition, key="/books/OL124M", publishers=["Akademsk naklada"], isbn_13=["9780253205636"])
    same = dict(work, entries=[one, two], size=2)
    assert rr.same_edition(source, [same])["isbn"] == "9780253205636"
    assert rr.isbn_set(dict(isbn_10=["0253205639"], isbn_13=["9780253205637"])) == set()
    for changed in [dict(two, isbn_13=["9780198807605"]), dict(two, publishers=one["publishers"]),
                    dict(two, by_statement="Ana Marija Kovač")]:
        assert not rr.same_edition(source, [dict(same, entries=[one, changed])])


def test_edited_book_only_when_named_editors_and_imprint_agree():
    src = dict(source, title="Javne politike u državama članicama", authors="Župan, Ana / Knez, Ivan")
    m = dict(DOI="10.1000/a", type="edited-book", ISBN=["9780253205636"], title=[src["title"]],
             publisher="Akademska naklada", editor=[dict(given="Ana", family="Župan"), dict(given="Ivan", family="Knez")])
    hit = rr.structured(src, m)
    assert hit["proposed"]["authors"] == "Ana Župan; Ivan Knez (ur.)"
    for changed in [dict(m, ISBN=[]), dict(m, editor=m["editor"][::-1]),
                    dict(m, publisher="Tuđa naklada"), dict(m, author=m["editor"])]:
        assert not rr.structured(src, changed)
    abbreviated = dict(src, authors="Župan, Ana i dr.", venue="Eight edition. Zagreb: Akademska naklada.")
    assert not rr.structured(abbreviated, dict(m, **{"edition-number": "7"}))
    assert rr.structured(abbreviated, dict(m, **{"edition-number": "8"}))


def test_long_article_requires_year_and_exact_range_for_abbreviated_lead():
    s = dict(source, title="Studentska participacija i povjerenje u lokalne institucije u gradu Zagrebu",
             authors="Župan i dr", venue="Časopis za političke studije 8(2): 101-121.")
    m = {"title": [s["title"]], "type": "journal-article", "ISSN": ["1234-5678"],
         "volume": "8", "issue": "2", "page": "101-121", "container-title": ["Časopis za političke studije: Journal"],
         "author": [{"given": "Ana", "family": "Župan"}, {"given": "Ivan", "family": "Knez"}],
         "issued": {"date-parts": [[2019]]}, "DOI": "10.1000/a"}
    def run(changes):
        reg = {"https://api.crossref.org/works/10.1000%2fa": dict(checkedAt=work["checkedAt"],
               body=dict(message={**m, **changes}))}
        return rr.run([dict(work="x.json", id="a", original=s)], reg, [], {})
    assert run({})[0]["proposed"]["authors"] == "Ana Župan; Ivan Knez"
    assert not run({"page": "101-120"})
    assert not run({"issued": {"date-parts": [[2018]]}})
    assert not run({"author": m["author"][::-1]})
