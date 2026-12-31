"""Offline catalogues, alternate languages and unsafe or incomplete rows."""
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discover_local as local


CHECKED = "2024-12-05T02:03:04Z"
ROW = dict(id="99", title="Grad", titleAlt="City", authors=["Ivić, Ana", "Horvat, Ivan"],
           year=2019, doi="https://doi.org/10.1000/AbC", url="https://hrcak.srce.hr/99")


def test_completed_index_and_checkpoint(tmp_path):
    path = tmp_path / "hrcak.json.gz"
    invalid = [dict(ROW, title="Bad", **change) for change in (
        {"url": "https://hrcak.srce.hr.malicious/99"}, {"id": "98"}, {"authors": []},
        {"authors": "Ivić, Ana"}, {"year": None})]
    with gzip.open(path, "wt", encoding="utf-8") as file:
        json.dump(dict(version=1, harvestedAt=CHECKED, records=[ROW, *invalid]), file)
    state = tmp_path / "state.json"
    state.write_text(json.dumps(dict(records={"99": ROW}, current={"set": "journal:4"}, done=[])), encoding="utf-8")
    for paths in [[path], [state], [path, state]]:
        rows = local.collect(paths)
        assert [x["title"] for x in rows] == ["City", "Grad"]
        assert rows[0]["authors"] == "Ana Ivić; Ivan Horvat"
        assert rows[0]["doi"] == "10.1000/abc"
        assert rows[0]["year"] == "2019"
        assert rows[0]["url"] == ROW["url"]
        assert rows[0]["provider"] == "hrcak"
        assert rows[0]["checkedAt"].endswith("+00:00")


def test_mods_master_and_author_roles(tmp_path):
    page = tmp_path / "page.xml"
    xml = f"""<OAI-PMH xmlns="{local.NS['o']}"><responseDate>{CHECKED}</responseDate>
      <ListRecords><record><header><datestamp>2020</datestamp></header>
      <metadata><modsCollection xmlns="{local.NS['m']}"><mods ID="master">
        <identifier type="urn">urn:nbn:hr:101:01234</identifier>
        <titleInfo usage="primary"><title>Mjesto</title><subTitle>Rad</subTitle></titleInfo>
        <titleInfo type="alternative"><title>Place</title></titleInfo>
        <originInfo><dateOther type="defended">2018-02-01</dateOther></originInfo>
        <name type="personal"><role><roleTerm>author</roleTerm></role>
          <namePart type="family">Ivić</namePart><namePart type="given">Ana</namePart></name>
        <name><role><roleTerm>mentor</roleTerm></role><namePart>Ivan</namePart></name>
      </mods></modsCollection></metadata></record></ListRecords></OAI-PMH>"""
    page.write_text(xml, encoding="utf-8")
    rows = local.collect(directories=[tmp_path])
    assert [r["title"] for r in rows] == ["Mjesto: Rad", "Place"]
    assert rows[0] == dict(title="Mjesto: Rad", year="2018", authors="Ana Ivić",
                           url="https://urn.nsk.hr/urn:nbn:hr:101:01234", doi="",
                           checkedAt="2024-12-05T02:03:04+00:00", provider="dabar")
    for before, after in (("master", "FILE0"), ("<header>", '<header status="deleted">'),
                          ("urn:nbn:hr:", "urn:nbn:de:"), ("author", "mentor"), ("defended", "deposited")):
        page.write_text(xml.replace(before, after), encoding="utf-8")
        assert not local.collect(directories=[page])
    page.write_text("<!DOCTYPE x>"+xml, encoding="utf-8")
    with pytest.raises(ValueError):
        local.collect(directories=[page])


def test_html_cache_digest_and_names(tmp_path):
    html = b"""<meta name="citation_title" content="D &amp; E">
      <meta name="citation_author" content="Long, Amy">
      <meta name="citation_publication_date" content="2012/07/01">"""
    path = tmp_path / ("a"*64+".bin")
    path.write_bytes(html)
    manifest = tmp_path / "downloads.json"
    manifest.write_text(json.dumps({ROW["url"]: dict(url=ROW["url"], file="old/"+path.name,
        kind="HTML", status=200, sha256=hashlib.sha256(html).hexdigest(), checkedAt=CHECKED)}), encoding="utf-8")
    row, = local.collect(caches=[manifest])
    assert (row["title"], row["authors"], row["year"]) == ("D & E", "Amy Long", "2012")
    path.write_bytes(html+b" ")
    assert not local.collect(caches=[manifest])
