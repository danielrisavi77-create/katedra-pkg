"""Regresije ugovora o citatima i jednostranim granicama iz Lektine projekcije."""
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.opc.part import Part
from docx.opc.packuri import PackURI
from docx.opc.constants import RELATIONSHIP_TYPE as RT

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "katedra-lite" / "scripts"
sys.path[:0] = [str(ROOT / "service"), str(SCRIPTS)]

from pack_profile import resolved_profile_from_hint
from manuscript_to_katedra import write_katedra
from check_rules import provjeri_opseg, OK, UPOZ
from citation_dialects import citation_fingerprint_file, resolve_style


def profile(**hint):
    return resolved_profile_from_hint(hint, "ustanova", "diplomski")


@pytest.mark.parametrize("key,style", [
    ("apa6", "apa"), ("apa7", "apa"), ("chicago-author", "autor-godina"),
    ("pravo-social-author", "autor-godina"), ("fpzg", "autor-godina"),
    ("vancouver", "vancouver"), ("ieee", "ieee"), ("harvard", "harvard"),
    ("pravo-fusnote", "legal-footnote"), ("chicago-notes", "legal-footnote"),
])
def test_dialect_and_checker_family(key, style, tmp_path):
    p = profile(citation=key)
    citation = p["citiranje"]
    assert citation["izvorni_stil"] == citation["dijalekt"] == key
    assert citation["izdanje"] == {"apa6": 6, "apa7": 7}.get(key)
    path = tmp_path / "resolved_profile.json"
    path.write_text(json.dumps(p), encoding="utf-8")
    assert resolve_style(None, path)[0] == style


@pytest.mark.parametrize("raw", [None, "custom", "unlisted"])
def test_no_fabricated_author_year(raw):
    p = profile(citation=raw)
    assert p["citiranje"]["stil"] is None
    assert p["citiranje"]["mjesto"] is None
    assert "nije dostupna" in p["napomene"][0]


def test_custom_keeps_student_choice_separate():
    p = profile(citation="custom", citationChoice="chicago-notes", citationOrigin="student")
    assert p["citiranje"]["izvorni_stil"] == "custom"
    assert p["citiranje"]["mjesto"] == "fusnota"
    assert p["citiranje"]["izvor"] == "student"
    assert p["status"] == "nepotvrdeno"


@pytest.mark.parametrize("bounds,count,expected", [
    ({"wordMin": 1000, "pageMin": 2}, 1200, OK),
    ({"wordMax": 1000, "pageMax": 3}, 500, OK),
    ({"wordMin": 1000, "pageMin": 5}, 400, UPOZ),
    ({"wordMax": 1000, "pageMax": 3}, 1500, UPOZ),
])
def test_partial_range(bounds, count, expected):
    p = profile(**bounds)
    r = p["struktura"]["opseg"]["diplomski"]
    assert None in r["rijeci"] and None in r["stranice"]
    report = Mock()
    provjeri_opseg(report, p, "diplomski", count)
    assert [call.args[3] for call in report.dodaj.call_args_list] == [expected, expected]


def test_word_footnote_is_not_parenthetical(tmp_path):
    manuscript = json.loads((Path(__file__).parent / "fixture_manuscript.json").read_text(encoding="utf-8"))
    write_katedra(manuscript, str(tmp_path), {"citation": "pravo-fusnote"}, str(SCRIPTS))
    style = json.loads((tmp_path / ".katedra/stanje.json").read_text(encoding="utf-8"))["citatni_stil"]
    assert style == "legal-footnote"
    path = tmp_path / "rad.docx"
    doc = Document()
    p = doc.add_paragraph("Tekst (Horvat, 2022).")
    doc.save(path)
    assert not citation_fingerprint_file(path, style)
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    p.add_run()._r.append(parse_xml(f'<w:footnoteReference {ns} w:id="1"/>'))
    body = f'<w:footnotes {ns}><w:footnote w:id="1"><w:p><w:r><w:t>Zakon o javnoj nabavi, NN 120/16.</w:t></w:r></w:p></w:footnote></w:footnotes>'
    part = Part(PackURI("/word/footnotes.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml", body.encode(), doc.part.package)
    doc.part.relate_to(part, RT.FOOTNOTES)
    doc.save(path)
    assert sum(citation_fingerprint_file(path, style).values()) == 1


def test_mef_abstract_is_not_manuscript_length():
    p = profile(id="mef-diplomski", wordMin=200, wordMax=400, pageMin=20)
    assert p["struktura"]["opseg"]["diplomski"] == {"stranice": [20, None]}
    assert any("sažetak" in note for note in p["napomene"])


def test_mef_doctoral_abstract_preserves_unrelated_short_limits():
    assert not profile(id="mef-doktorski", wordMax=200)["struktura"]["opseg"]
    assert profile(id="seminar", wordMax=200)["struktura"]["opseg"]["diplomski"]["rijeci"] == [None, 200]
