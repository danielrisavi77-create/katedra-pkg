import json
from pathlib import Path
import sys
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify_sources as v


def check(message, doi="10.1234/abc", naslov="Politika"):
    source = dict(autor="Horvat", naslov=naslov, godina="2024", doi=doi,
                  url="https://example.org/article", unos="Horvat (2024). Politika")
    with patch.object(v, "_zahtjev", return_value=(200, json.dumps({"message": message}).encode(), None)):
        return v.provjeri_izvor(source)


def test_wrong_doi():
    item = check({"DOI": "10.1234/def", "title": ["Politika"]})
    assert item["blocking"] and item["verification"]["status"] == v.CONFLICT


def test_retraction_and_missing_title():
    for message in [{"DOI": "10.1234/abc"}, {"title": ["Politika"], "updated-by": [{"type": "retraction"}]}]:
        assert check(message)["verification"]["status"] == v.UNVERIFIED
    assert check({"title": ["Politika"]}, naslov="")["verification"]["status"] == v.UNVERIFIED


def test_locator_needs_identity_review():
    item = check({}, doi="")
    assert item["verification"]["scope"] == "locator"
    assert not item["verification"]["identity_verified"]
    assert v.zahtjevi_covjeka([item])[0]["oznaka"] == "Adresa"


def test_title_and_doi_do_not_confirm_a_claim():
    item = check({"DOI": "10.1234/ABC", "title": ["Politics", "Politika"],
                  "author": [{"family": "Horvat"}], "issued": {"date-parts": [[2024]]}})
    assert item["verification"]["identity_verified"]
    assert item["verification"]["claim_support"] == "not_checked"
    assert not v.zahtjevi_covjeka([item])


def test_official_act_requires_eli_title_author_and_year():
    source = dict(autor="Hrvatski sabor", naslov="Zakon o volonterstvu, NN 58/07", godina="2007",
                  doi="", url="https://narodne-novine.nn.hr/clanci/sluzbeni/2007_06_58_1863.html",
                  unos="Hrvatski sabor (2007). Zakon o volonterstvu.")
    html = (b'<title>Zakon o volonterstvu</title><h1>HRVATSKI SABOR</h1>'
            b'<a href="https://narodne-novine.nn.hr/eli/sluzbeni/2007/58/1863">')
    with patch.object(v, "_zahtjev", return_value=(200, html, None)):
        assert v.provjeri_izvor(source)["verification"]["identity_verified"]
        for changes in (dict(autor="Vlada"), dict(godina="2015"), dict(naslov="Zakon o volonterstvu, NN 58/13")):
            assert not v.provjeri_izvor(dict(source, **changes))["verification"]["identity_verified"]
    with patch.object(v, "_zahtjev", return_value=(200, b'<title>Confirm</title>', None)):
        assert not v.provjeri_izvor(source)["verification"]["identity_verified"]


def test_conditional_is_not_present_tense():
    import provjeri_jezik
    import re
    rule = next(r for r in provjeri_jezik.PRAVILA if r['id'] == 'da_prezent')
    assert not re.search(rule['uzorak'], "Koliko brašna treba da bi se dobio kruh?")
    assert re.search(rule['uzorak'], "To treba da se učini.")


def test_crossref_encoded_emphasis():
    assert v.crossref_varijante_naslova({"title": ["Les &lt;em&gt;Ecrits politiques&lt;/em&gt;"]}) == ["Les Ecrits politiques"]


def test_acts_and_sessions(tmp_path):
    for author, year, dates, mark in [('Hrvatski sabor', '2007', ['NN 58/07', 'NN 71/07'], 'NN 58/2007'),
                                      ('Senat Sveučilišta u Zagrebu', '2022', ['25. listopada', '15. studenoga'], '25. listopada')]:
        items = [v.rastavi(f'{author} ({year}). Dokument {date}.') for date in dates]
        path = tmp_path / 'rad.txt'
        path.write_text(f'Tekst ({author}, {year}, {mark}, str. 5).', encoding='utf8')
        r = v.pokrivenost(str(path), items, 'autor-godina')
        assert r['necitirani'] == items[1:] and not r['bez_izvora']


def test_multi_author_with_distinct_locators_and_suffix(tmp_path):
    items = [v.rastavi(f'{author}, I. ({year}). Primjer.')
             for author, year in [('Bagić', '2015'), ('Baketa', '2021'), ('Weber', '1918a'), ('Weber', '1918b')]]
    path = tmp_path / 'rad.txt'
    path.write_text('Tekst (Bagić i Gvozdanović, 2015, str. 4 i Baketa i sur., 2021, str. 5–6). '
                    'Weber (1918b, 177–178) tvrdi.', encoding='utf8')
    result = v.pokrivenost(str(path), items, 'autor-godina')
    assert result['necitirani'] == items[2:3]
    assert not result['bez_izvora']


def test_unknown_issue_does_not_match_another_act(tmp_path):
    source = v.rastavi('Hrvatski sabor (2007). Zakon NN 58/07.')
    path = tmp_path / 'rad.txt'
    path.write_text('Tekst (Hrvatski sabor, 2007, NN 71/07, čl. 3.).', encoding='utf8')
    result = v.pokrivenost(str(path), [source], 'autor-godina')
    assert result['necitirani'] == [source] and result['bez_izvora']


def test_historical_and_undated_entries():
    item = v.rastavi('Office of the Historian (b. g.) Sputnik, 1957. Milestones in History.')
    assert item['godina'] is None and 'Sputnik' in item['naslov']
    assert v.rastavi('Assemblée nationale (1789) Declaration of Human and Civic Rights.')['godina'] == '1789'
    board = 'Odbor za Ustav, Poslovnik i politički sustav Hrvatskoga sabora'
    assert v.rastavi(board + ' (2010) Ustav Republike Hrvatske.')['autori'] == [board]
