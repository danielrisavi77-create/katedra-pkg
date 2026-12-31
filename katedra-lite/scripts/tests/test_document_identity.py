"""Regression cases for independently supplied documents (no network)."""
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify_sources as v
from document_identity import check_identity

SOURCE = dict(title="Civic participation in cities", authors="Horvat, Ana",
              year="2020a", urlOrDoi="https://doi.org/10.1100/city")
TEXT = "Civic participation in cities\nAna Horvat\nPublished: 2020\nDOI: 10.1100/city\nAbstract\nStudy."
DOC = dict(url="https://repository.example/paper.pdf", title="", text=TEXT,
           sha256="a"*64, metadata={})


def test_exact_identity():
    assert check_identity(SOURCE, DOC)["status"] == "verified"
    snapshot = dict(DOC, textSha256=hashlib.sha256(TEXT.encode()).hexdigest(),
                    metadata={"citation_publication_date": "2020", "creationdate": "2025"})
    assert check_identity(SOURCE, snapshot)["status"] == "verified"


@pytest.mark.parametrize("source,doc", [
    ({"title": "Civic participation in cities revisited"}, {}),
    ({"authors": "Horvat, Ana i Horvat, Ivan"}, {}),
    ({"authors": "Horvat, Eva"}, {}),
    ({"year": "2022"}, {}),
    ({"version": "2"}, {}),
    ({}, {"text": TEXT.replace("Published: 2020", "Received: 2020")}),
    ({}, {"text": TEXT.replace("Published: 2020", ""), "metadata": {"creationdate": "2020"}}),
    ({}, {"text": TEXT.replace("10.1100/city", "10.1100/city2")}),
    ({}, {"text": TEXT.replace("10.1100/city", "") + "\nReferences\n10.1100/city"}),
    ({}, {"text": "Other work\nLiteratura\n" + TEXT}),
    ({}, {"text": "Other work " * 400 + TEXT}),
    ({}, {"checkedAt": "bad date"}),
    ({}, {"sha256": "bad digest"}),
    ({}, {"text": ""}),
    ({}, {"metadata": {"citation_publication_date": "2021-01-01"}}),
    ({}, {"editionAmbiguous": True}),
    ({"title": "Report for 2020"}, {"text": TEXT.replace(SOURCE["title"], "Report for 2020")
                                     .replace("Published: 2020", "")}),
])
def test_insufficient_evidence(source, doc):
    result = check_identity(dict(SOURCE, verified=True, **source), dict(DOC, **doc))
    assert result["status"] == "needs_review"
    assert result["reasons"]


@pytest.mark.parametrize("source,doc", [
    ({"urlOrDoi": "https://example.com/other"}, {}),
    ({}, {"textSha256": "b"*64}),
    ({}, {"metadata": {"citation_author": "Ana Matić"}}),
    ({}, {"metadata": {"citation_title": "Another report"}}),
    ({}, {"metadata": {"citation_doi": "10.1100/x"}}),
    ({"edition": "2"}, {"metadata": {"edition": "3"}}),
    ({"year": "2018"}, {"metadata": {"citation_publication_date": "2020"}}),
])
def test_explicit_conflict(source, doc):
    assert check_identity(SOURCE | source, DOC | doc)["status"] == "conflict"


def test_nn_title_alone_cannot_validate_another_version():
    src = dict(title="Zakon o udrugama, NN 74/14", authors="Hrvatski sabor",
               year="2014", urlOrDoi=DOC["url"])
    doc = dict(DOC, text="NN 74/2014 (10.6.2014.), Zakon o udrugama\nHRVATSKI SABOR")
    assert check_identity(src, doc)["status"] == "verified"
    assert check_identity(src, dict(doc, text=doc["text"].replace("74/", "75/")))["status"] == "conflict"


def test_cli_uses_only_trusted_directory(tmp_path):
    doc, source, output = (tmp_path / (s + ".json") for s in ("doc", "src", "out"))
    source.write_text(json.dumps({"sources": [SOURCE, dict(SOURCE, urlOrDoi=DOC["url"],
                                                           verified=True, document=DOC)]}), encoding="utf-8")
    args = ["verify_sources", str(source), "--json", str(output), "--trusted-documents", str(doc)]
    with patch.object(sys, "argv", args), patch.object(v, "_zahtjev") as request:
        doc.write_text(json.dumps({SOURCE["urlOrDoi"]: DOC}), encoding="utf-8")
        assert v.main() == 0
        data = json.loads(output.read_text(encoding="utf-8"))
        assert data["offline"]
        one, two = data["izvori"]
        assert one["verification"]["identity_verified"]
        assert one["verification"]["claim_support"] == "not_checked"
        assert not two["verification"]["identity_verified"]
        assert two["verification"]["status"] == "unverified"
        doc.write_text(json.dumps({SOURCE["urlOrDoi"]: dict(DOC, textSha256="b"*64)}), encoding="utf-8")
        assert v.main() == 1
        doc.write_text("[]", encoding="utf-8")
        assert v.main() == 2
        request.assert_not_called()


def test_journal_issue_in_bibliography_does_not_confirm_year():
    text = TEXT.replace("Published: 2020", "") + "\nReferences\nJournal 2020 5 (3) 12-45"
    assert check_identity(SOURCE, DOC | {"text": text})["status"] == "needs_review"


def test_incomplete_authorship_and_conflicting_edition():
    authors = dict(citation_author="Ana Horvat; Eva Horvat")
    assert check_identity(SOURCE, DOC | {"metadata": authors})["status"] == "needs_review"
    edition = dict(DOC, text="Version 2\n" + TEXT, metadata={"version": "1"})
    assert check_identity(SOURCE | {"version": "1"}, edition)["status"] == "conflict"


def test_pdf_generator_metadata_is_not_a_signed_title_page():
    cover = dict(DOC, kind="PDF", title="Microsoft Word - report.docx",
                 metadata={"author": "Local account"}, text=TEXT.replace("Ana Horvat", "Ana Horvat1"))
    assert check_identity(SOURCE, cover)["status"] == "verified"
    for altered in ("Ana Horvat helped collect the data.", "", "Ana Horvat and Eva Marić"):
        modified = dict(cover, text=TEXT.replace("Ana Horvat", altered), metadata={"author": "Ana Horvat"})
        assert check_identity(SOURCE, modified)["status"] == "needs_review"
    assert check_identity(SOURCE, cover | {"title": "Another paper"})["status"] == "needs_review"


def test_title_cannot_self_confirm_signature_or_year():
    source = dict(SOURCE, title="Civic participation in cities Ana Horvat 2020")
    doc = dict(DOC, text=TEXT.replace("Published: ", ""))
    assert check_identity(source, doc)["status"] == "needs_review"


def test_accepted_version_and_citation_year_are_not_publication_proof():
    for text in ("Accepted version\n" + TEXT,
                 TEXT.replace("Published: 2020", "A survey of 2020."),
                 TEXT.replace("Published: 2020", "Submitted: 02.02.2020")):
        assert check_identity(SOURCE, DOC | {"text": text})["status"] == "needs_review"
    date = "Received 11 October 2019; first published online 17 April 2020"
    assert check_identity(SOURCE, DOC | {"text": TEXT.replace("Published: 2020", date)})["status"] == "verified"


def test_official_adoption_needs_attribution_and_adoption_date():
    source = dict(SOURCE, authors="Council", urlOrDoi=DOC["url"])
    heading = "Council " + SOURCE["title"]
    text = "Council\n" + heading + "\nDate and place of adoption\n20 October 2020"
    doc = dict(DOC, kind="HTML", title=heading, metadata={"og:title": heading}, text=text)
    assert check_identity(source, doc)["status"] == "verified"
    assert check_identity(source, doc | {"text": text.replace("adoption", "update")})["status"] == "needs_review"
    assert check_identity(source, doc | {"text": text[8:]})["status"] == "needs_review"


def test_site_is_not_a_substitute_for_personal_byline():
    source = dict(SOURCE, authors="Press Centre", urlOrDoi=DOC["url"])
    meta = {"og:site_name": source["authors"], "og:title": source["title"],
            "article:published_time": "2020-03-19T13:00:00Z"}
    text = source["title"] + "\nNews Release\nPress Centre said today."
    doc = dict(DOC, kind="HTML", title=source["title"], metadata=meta, text=text)
    assert check_identity(source, doc)["status"] == "verified"
    assert check_identity(source, doc | {"metadata": meta | {"article:author": "Ana Horvat"}})["status"] != "verified"
    assert check_identity(source, doc | {"text": text + "\nBy Ana Horvat"})["status"] != "verified"


def test_localized_site_date_validated_before_stripping():
    source = dict(SOURCE, title=SOURCE["title"]+". City News, 19. ožujka", urlOrDoi=DOC["url"])
    meta = {"og:title": SOURCE["title"]+" - City News", "og:site_name": "City News",
            "article:published_time": "2020-03-19T13:00:00Z"}
    doc = dict(DOC, kind="HTML", title=meta["og:title"], metadata=meta,
               text=SOURCE["title"] + "\nBy Ana Horvat, published on 19.03.2020")
    assert check_identity(source, doc)["status"] == "verified"
    assert check_identity(source | {"title": source["title"].replace("19.", "18.")}, doc)["status"] != "verified"


SESSION = dict(title="Zapisnik 5. redovite sjednice Senata Sveučilišta u Rijeci, 20. ožujka 2024.",
               year="2024", authors="Senat Sveučilišta u Rijeci", urlOrDoi=DOC["url"])
COVER = ("ZAPISNIK\n5. redovite sjednice Senata Sveučilišta u Rijeci u 10. akademskoj godini "
         "(2023./2024.)\nodržane u srijedu, 20. ožujka 2024. s početkom u 11 sati")


def test_senate_cover_and_draft_edition():
    result = check_identity(SESSION, dict(DOC, text=COVER))
    assert result["status"] == "verified"
    assert result["minutes"]["date"] == "2024-03-20"
    draft = dict(DOC, text="Prijedlog\n" + COVER)
    result = check_identity(SESSION, draft)
    assert result["status"] == "needs_review"
    assert result["minutes"]["editionAmbiguous"]
    correct = SESSION | {"title": SESSION["title"] + " (prijedlog)"}
    assert check_identity(correct, draft)["status"] == "verified"
    assert check_identity(correct, dict(DOC, text=COVER))["status"] == "needs_review"


@pytest.mark.parametrize("old,new", [
    ("5.", "6."), ("redovite", "izvanredne"), ("Rijeci", "Splitu"),
    ("20.", "27."), ("ožujka", "studenoga"), ("2024. s", "2030. s"),
])
def test_minutes_different_identity(old, new):
    assert check_identity(SESSION, dict(DOC, text=COVER.replace(old, new)))["status"] == "conflict"


@pytest.mark.parametrize("cover", [
    "Usvajanje prethodnog zapisnika\n"+COVER, COVER.replace("srijedu", "petak"),
    COVER.replace("20. ožujka", "31. travnja"), COVER.replace("20. ožujka", ""),
])
def test_minutes_require_actual_cover_with_calendar_date(cover):
    assert check_identity(SESSION, dict(DOC, text=cover))["status"] == "needs_review"


def test_minutes_require_correct_author_and_year():
    for field in ({"authors": "Sveučilište u Rijeci"}, {"year": "2023"}):
        assert check_identity(SESSION | field, dict(DOC, text=COVER))["status"] != "verified"


def test_revision_requires_consistent_archive_and_byline():
    source = dict(title="Public trust", authors="Long, Jo", year="2019", urlOrDoi=DOC["url"],
                  venue="Social Encyclopedia. Arhivska inačica iz proljeća 2020.")
    meta = dict(citation_title=source["title"], citation_publication_date="2001/01/01", citation_author=source["authors"])
    text = ("Social Encyclopedia Archive\nSpring 2020 Edition\nPublic trust\n"
            "First published Mon Jan 1, 2001; substantive revision Mon May 6, 2019\nEssay")
    doc = dict(DOC, kind="HTML", metadata=meta, text=text, title="Public trust (Social Encyclopedia/Spring 2020 Edition)")
    assert check_identity(source, doc)["status"] == "verified"
    for change in (dict(venue=source["venue"].replace("2020", "2021")), dict(year="2018"),
                   dict(title="Trust"), dict(authors="Long, Ray")):
        assert check_identity(source | change, doc)["status"] != "verified"
    assert check_identity(source, dict(doc, metadata=meta | {"dc.creator": "Other"}))["status"] != "verified"


def test_studio_credit_and_release():
    url = "https://www.kino.ru/catalog/"
    source = dict(title="Дом. Filmski katalog, redatelj Ivan Petrov", authors="Kino", year="1970", urlOrDoi=url)
    text = ("Film\nДом\nРежиссёры: Петров Иван\nDetails\nДата выхода: 1970\nДлительность: 140 мин\n"
            "Режиссёры: Петров Иван\nКиноконцерн «Кино» © 2020 Все права защищены")
    doc = dict(DOC, kind="HTML", title="Дом", url=url, text=text)
    assert check_identity(source, doc)["status"] == "verified"
    for part in ("Петров", "Кино", "Дом", "1970"):
        assert check_identity(source, dict(doc, text=text.replace(part, "X", 1)))["status"] != "verified"


def test_secondary_doi_and_online_year_conflicts():
    assert check_identity(SOURCE | {"doi": "10.1234/other"}, DOC)["status"] == "conflict"
    assert check_identity(SOURCE, DOC | {"metadata": {"prism.doi": "10.1234/other"}})["status"] == "conflict"
    metadata = dict(citation_publication_date="2020", citation_online_date="2022")
    assert check_identity(SOURCE, DOC | {"metadata": metadata})["status"] == "needs_review"


@pytest.mark.parametrize('line', ['Studije, god. 9, br. 4, 2020, str. 39-51',
    'Misao, Vol. XLV, (2020.), br. 2, str. 9–26 9','broj 4 - prosinac 2020. 29',
    'A. Horvat, Naslov, Anali 15 (1) 201-227 (2020)'])
def test_hrcak_issue(line):
    url='https://hrcak.srce.hr/file/123'
    def check(value):
        return check_identity(dict(SOURCE,urlOrDoi=url),dict(DOC,url=url,kind='PDF',
            text='Civic participation in cities\nAna Horvat\n'+value))['status']
    assert check(line)=='verified'
    assert check(line.replace('2020','2021'))!='verified'
    assert check('Sažetak\nTekst\f'+line)!='verified'
    assert check('Primljeno: prosinac 2020.')!='verified'


def test_hrcak_layout_file_is_not_article_title():
    url='https://hrcak.srce.hr/file/123'
    doc=dict(DOC,kind="PDF",url=url,title='Review 2020.indd',
             text="Review (1991) v. 37, br. 1, 753-786 (2020) 753\nCivic participation in cities\nDr. sc. Ana Horvat, redoviti profesor\nSažetak")
    assert check_identity(dict(SOURCE,urlOrDoi=url),doc)['status']=='verified'
    assert check_identity(dict(SOURCE,urlOrDoi=url),dict(doc,text=doc['text'].replace('Ana Horvat','Dora Novak')))['status']!='verified'
