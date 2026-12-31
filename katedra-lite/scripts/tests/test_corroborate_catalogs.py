from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from corroborate_catalogs import match


def test_reject_contradictory_multiple_and_wrong_editions():
    src=dict(title="Politika u Hrvatskoj",authors="Horvat, Ana",year="2021")
    hit=dict(src, authors="Ana Horvat", provider="openalex",url="https://openalex.org/W123",doi="",
             checkedAt="2026-01-01T00:00:00Z")
    assert match(src,[hit])["url"]==hit["url"]
    for change in (dict(url=hit["url"]+"1"),dict(doi="10.1000/a"),dict(authors="Ana Novak")):
        assert not match(src,[hit,dict(hit,**change)])
    assert not match(src,[dict(hit,year="2020")])
    assert not match(src,[dict(hit,url="https://openalex.org.evil/W1")])
