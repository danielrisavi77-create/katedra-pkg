import sys
from pathlib import Path
import json
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import public_pdfs as pdf


@pytest.mark.parametrize("url", [
    "http://example.org/a.pdf", "https://example.org@bad.org/a.pdf", "https://example.org:443/a.pdf",
    "https://example.org.bad.org/a.pdf", "https://localhost/a.pdf", "file:///a.pdf", "https://example.org/a.html"
])
def test_unapproved(url):
    assert not pdf.allowed(url, {"example.org"})


def test_separate_article_permission():
    assert pdf.allowed("https://example.org/a.pdf", {"example.org"})
    url = "https://example.org/text/article"
    assert not pdf.allowed(url, {"example.org"})
    assert pdf.allowed(url, {"example.org"}, True)
    assert not pdf.allowed(url+"?q=test", {"example.org"}, True)


def test_private_resolution(monkeypatch, tmp_path):
    monkeypatch.setattr(pdf.socket, "getaddrinfo", lambda *a, **k: [(0,0,0,0,("127.0.0.1",443))])
    with pytest.raises(ValueError, match="address"):
        pdf.fetch("https://example.org/x.pdf", tmp_path, {"example.org"})


def test_deduplicate_and_stop(monkeypatch, tmp_path):
    from urllib.error import HTTPError
    seen = []

    def fail(url, *_):
        seen.append(url)
        raise HTTPError(url,429,"",{},None)

    monkeypatch.setattr(pdf,"fetch",fail)
    urls = ["https://example.org/"+x+".pdf" for x in "aabc"]
    (tmp_path/"a.json").write_text(json.dumps({"sources":[{"url":u} for u in urls]}), encoding="utf-8")
    assert pdf.run(tmp_path,tmp_path/"out",{"example.org"},{urls[-1]})==0
    assert seen == urls[:1]
    assert json.loads((tmp_path/"out/log.json").read_text(encoding="utf-8"))[urls[2]]=="deferred"


def test_primary_article_only_when_title_matches():
    import hashlib
    title = "Research into environmental economics"
    body = "<article><h1>"+title+"</h1><p>"+"Findings. "*160+"</p><footer>Extra</footer></article>"
    data = ("<article>Other news</article>"+body+"Navigation").encode()
    doc = dict(kind="HTML",sha256=hashlib.sha256(data).hexdigest(),metadata={},title=title)
    result = pdf.isolate_article(doc, data)
    assert result["text"].startswith(title) and result["text"].endswith("Findings.")
    assert pdf.isolate_article(dict(doc,title="Something completely different"),data).get("extraction") is None
    with pytest.raises(ValueError):
        pdf.isolate_article(doc,b"wrong")
