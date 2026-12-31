"""Croatian discovery with no external requests."""
from pathlib import Path
import sys
from unittest.mock import patch, Mock
from urllib.error import HTTPError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discover_croatian as hr


CHECKED = "2024-01-01T04:05:06Z"
SRC = dict(title="Politika i turizam", year="2012", authors="Ivić, Ana")
ITEM = dict(title="Politika i turizam", year="2012", authors="Ana Ivić", provider="hrcak",
            url="https://hrcak.srce.hr/123", doi="", checkedAt=CHECKED)
URL = "https://narodne-novine.nn.hr/clanci/sluzbeni/2019_01_22_411.html"
ELI = "https://narodne-novine.nn.hr/eli/sluzbeni/2019/22/411"


def test_title_alone_cannot_identify_review():
    review = dict(ITEM, authors="Ana Horvat", url="https://hrcak.srce.hr/124")
    nearby = dict(ITEM, title="Politika i sport", url="https://hrcak.srce.hr/125")
    idx = hr.local_index([review, nearby, ITEM, ITEM | {"url": "https://example.com/123"}])
    assert hr.candidates(SRC, idx) == [ITEM]
    assert not hr.candidates(SRC | {"authors": ""}, idx)
    assert not hr.candidates(SRC | {"urlOrDoi": "https://example.com"}, idx)


def test_separate_candidate_preserves_record_year():
    idx = hr.local_index([ITEM, ITEM | {"checkedAt": "2018-01-01T00:00:00Z"}])
    assert hr.candidates(SRC | {"title": 'Politika i „turizam”, diplomski rad', "year": "2013"}, idx) == [ITEM]


def test_amendment_never_relabelled_as_base_act():
    body = (f'<title>Zakon o izmjenama Zakona o školstvu</title><a href="{ELI}"></a>'
            '<td><span>Donositelj:</span> Hrvatski sabor </td>').encode()
    record = dict(checkedAt=CHECKED, sha256=hr.digest(body))
    result = hr.gazette_record(URL, body, record)
    assert result["title"] == "Zakon o izmjenama Zakona o školstvu"
    assert result["authority"] == "Hrvatski sabor"
    assert not hr.gazette_record(URL.replace("411", "412"), body, record)
    assert not hr.gazette_record(URL.replace("_22_", "_23_"), body, record)


def test_search_constrained_to_cited_issue_and_year():
    source = dict(title="Zakon o školstvu", year="2019a", venue="Narodne novine, br. 22/19.")
    reader = Mock()
    links = [URL, URL, URL.replace("2019", "2018"), URL.replace("_22_", "_32_")]
    reader.get.return_value = ("".join(f'<a href="{x.removeprefix(hr.NN)}">' for x in links).encode(), {})
    assert hr.gazette_links(source, reader) == [URL]
    assert hr.safe(reader.get.call_args.args[0])
    for change in ({"year": "2017"}, {"venue": "Book"}, {"title": "Članak o školstvu"}):
        assert not hr.gazette_links(source | change, reader)
    reader.get.assert_called_once()


def test_only_public_files_of_the_same_master(tmp_path):
    xml = f"""<OAI-PMH xmlns="{hr.NS['o']}"><ListRecords><record><header/>
      <metadata><modsCollection xmlns="{hr.NS['m']}"><mods ID="master">
        <identifier type="urn">urn:nbn:hr:114:123</identifier><identifier type="local">fpzg:5</identifier>
        <accessCondition type="restriction on access">openAccess</accessCondition></mods>
      <mods ID="FILE0"><location><url access="primary display">https://repozitorij.fpzg.unizg.hr/object/fpzg:5/FILE0</url></location>
      <accessCondition type="restriction on access">openAccess</accessCondition></mods></modsCollection>
      </metadata></record></ListRecords></OAI-PMH>"""
    page = tmp_path/"x.xml"
    page.write_text(xml, encoding="utf-8")
    assert hr.open_files([tmp_path]) == {"https://urn.nsk.hr/urn:nbn:hr:114:123": "https://repozitorij.fpzg.unizg.hr/object/fpzg:5/FILE0"}
    for change in (xml.replace("openAccess", "closedAccess", 1), xml.replace("fpzg:5/", "fpzg:6/"),
                   xml.replace("<header/>", '<header status="deleted"/>')):
        page.write_text(change, encoding="utf-8")
        assert not hr.open_files([tmp_path])


@pytest.mark.parametrize("url", [URL+"?x=3", URL.replace("nn.hr", "nn.hr.example"), "https://127.0.0.1/a",
                                 "http://hrcak.srce.hr/file/123", "https://hrcak.srce.hr/123/../456"])
def test_no_arbitrary_fetches(tmp_path, url):
    with patch.object(hr, "build_opener", side_effect=AssertionError):
        assert not hr.Reader(tmp_path, False).get(url)


def test_access_limit_persisted(tmp_path):
    with patch.object(hr, "build_opener") as opener:
        opener.return_value.open.side_effect = HTTPError(URL, 429, "Limit", {"Retry-After": "100"}, None)
        assert not hr.Reader(tmp_path, False).get(URL)
        assert not hr.Reader(tmp_path, False).get(URL.replace("411", "412"))
        opener.assert_called_once()


def test_wrong_edition_proposes_only_verified_match_and_never_mutates():
    source = dict(id="src-2", title="Zakon o školstvu, (NN 41/18)", year="2018",
                  authors="Hrvatski sabor", urlOrDoi=URL)
    entry = dict(eli=ELI, title="Zakon o izmjenama Zakona o školstvu", authority="Hrvatski sabor")
    report = hr.mismatch("work.json", source, URL, entry)
    assert report["issues"] == ["edition", "title"]
    assert report["linked"] and report["url"] == URL
    def article(path, title):
        y, _, issue, item = path.split("_")
        eli = f"{hr.NN}/eli/sluzbeni/{y}/{issue}/{item}"
        content = f'<title>{title}</title><a href="{eli}"></a><h1>Hrvatski sabor</h1>'.encode()
        return (content, dict(sha256=hr.digest(content), checkedAt=CHECKED))
    base = "/clanci/sluzbeni/1999_04_38_401.html"
    edition = "/clanci/sluzbeni/2018_03_41_502.html"
    listing = (f'<a href="{base}">Zakon o školstvu <span class="score"></span></a>'
               f'<a href="{edition}">{entry["title"]} <span class="score"></span></a>')
    responses = {hr.search_url("Zakon o školstvu"): (listing.encode(), {}),
                 hr.NN+base: article("1999_04_38_401", "Zakon o školstvu"),
                 hr.NN+edition: article("2018_03_41_502", entry["title"])}
    reader = Mock()
    reader.get.side_effect = responses.get
    hr.correction(report, source, reader)
    assert report["suggestedUrl"] == hr.NN+edition
    assert report["originalUrl"] == hr.NN+base
    assert source["urlOrDoi"] == URL
    responses[hr.NN+edition] = article("2018_03_41_503", entry["title"])
    another = hr.mismatch("work.json", source, URL, entry)
    hr.correction(another, source, reader)
    assert "suggestedUrl" not in another


def test_authority_abbreviation_does_not_change_edition():
    entry = dict(eli=ELI, title="Strategija turizma", authority="Ministarstvo turizma")
    source = dict(id="src-1", title=entry["title"], year="2019b", urlOrDoi=URL,
                  authors="MINT (Ministarstvo turizma Republike Hrvatske)")
    assert not hr.mismatch("work.json", source, URL, entry)
    report = hr.mismatch("work.json", source | {"authors": "Hrvatski sabor"}, URL, entry)
    assert report["issues"] == ["authority"]
    assert "suggestedUrl" not in report


def test_snapshot_replay_requires_same_provider_title_and_text():
    text = ITEM["title"]
    prior = dict(url="https://hrcak.srce.hr/file/123", kind="PDF", text=text, sha256="1"*64,
                 textSha256=hr.digest(text.encode()))
    assert hr.prior_snapshot(ITEM, prior, {})["landingPage"] == ITEM["url"]
    for change in ({"landingPage": "https://hrcak.srce.hr/124"}, {"url": URL}, {"text": text+"!"},
                   {"evidenceUrl": "https://hrcak.srce.hr/file/999"}):
        assert not hr.prior_snapshot(ITEM, prior | change, {})
    assert not hr.prior_snapshot(ITEM | {"title": "Razvoj turizma"}, prior, {})


def test_terminal_summary_requires_author_and_title_not_bibliography():
    row = ITEM | {"title": "Public politics and tourism in the region"}
    page = "Ana Ivić*\nPublic politics\nand tourism in              234\n the region**\nSUMMARY: Tourism is..."
    assert hr.translated_title(row, [page])
    assert not hr.translated_title(row, [page.replace("SUMMARY", "Bibliography")])
    assert not hr.translated_title(row, [page.replace("Ivić", "Horvat")])
    assert not hr.translated_title(row, [page.replace("tourism", "policing")])


def test_journal_suffix_and_typo_candidates_require_year_and_author():
    row = ITEM | {"title": "Public politics and tourism in the region"}
    idx = hr.local_index([row])
    for title in (row["title"]+". Politika 16(2): 44-56", row["title"].replace("tourism", "torism")):
        source = SRC | {"title": title}
        assert hr.candidates(source, idx) == [row]
        assert not hr.candidates(source | {"year": "2021"}, idx)
        assert not hr.candidates(source | {"authors": "Perić, Ana"}, idx)


def test_dangling_volume_candidate_keeps_original_publication_year():
    row = ITEM | {"title": "Public politics and tourism in the region"}
    source = SRC | {"title": row["title"]+", Anali Vol.", "year": "2013"}
    assert hr.candidates(source, hr.local_index([row])) == [row]
    assert not hr.candidates(source | {"authors": "Perić, Ana"}, hr.local_index([row]))
