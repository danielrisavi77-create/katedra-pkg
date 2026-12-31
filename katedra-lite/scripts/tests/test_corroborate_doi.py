import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import corroborate_doi as cr


def test_requery_only_registry_and_reuse_cache(tmp_path, monkeypatch):
    doi = "10.1000/a"
    calls = []

    def read(url):
        calls.append(url)
        return dict(DOI=doi, title=["Metadata"])

    monkeypatch.setattr(cr,"read",read)
    candidates = [dict(provider="openalex",doi=d) for d in (doi,"https://other.invalid",doi+"b")]
    rows = [dict(work="a", id=str(i), candidates=candidates) for i in range(2)]
    result = cr.corroborate(rows, [], tmp_path/"cache",tmp_path/"out.json")
    assert len(result)==2 and all(r['doi']==doi for r in result)
    assert calls==[cr.API+"/10.1000%2Fa",cr.API+"/10.1000%2Fab"]


def test_retry_missing_registry_route_only(tmp_path, monkeypatch):
    doi = "10.1000/a"
    calls = []
    def fetch(url):
        calls.append(url)
        if "%2F" in url:
            return None
        return dict(DOI=doi, title=["Metadata"])
    monkeypatch.setattr(cr,"read",fetch)
    rows = [dict(work="a", id="s", candidates=[dict(provider="openaire",doi=doi)])]
    assert len(cr.corroborate(rows, [], tmp_path/"cache",tmp_path/"out.json"))==1
    assert calls==[cr.API+"/10.1000%2Fa",cr.API+"/10.1000/a"]
    def refused(url):
        calls.append(url)
        raise RuntimeError("unavailable")
    monkeypatch.setattr(cr,"read",refused)
    assert not cr.corroborate(rows, [], tmp_path/"other",tmp_path/"out.json")
    assert len(calls)==3
