import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scan_ocr as o

@pytest.mark.parametrize('quality',[90,59])
def test_mixed_pages(monkeypatch,quality):
    pages=["Izvorni tekst", "", "Nastavak"]
    calls=[]
    def read(data,num,end):
        calls.append(num)
        return ("Čitljiv odlomak iz izvora na fizičkoj drugoj stranici. "*4,quality)
    monkeypatch.setattr(o,"recognize",read)
    result=o.recover(b"%PDF-1",pages,force=True)
    assert calls==[2] and pages[0]=="Izvorni tekst" and pages[2]=="Nastavak"
    assert result["pages"][0]["page"]==2
    assert bool(pages[1])==(quality==90)
    assert result["pages"][0]["accepted"]==(quality==90)

def test_limits(monkeypatch):
    monkeypatch.delenv("KATEDRA_OCR",raising=False)
    assert o.recover(b"%PDF-",[""])=={}
    with pytest.raises(ValueError):
        o.recover(b"html",[""],force=True)
    def timeout(*_):raise TimeoutError()
    monkeypatch.setattr(o,"recognize",timeout)
    report=o.recover(b"%PDF-",[""]*34,force=True)
    assert sorted(report["skipped"])==list(range(2,35))
    assert not report["pages"][0]["accepted"]


def test_mixed_margin_order():
    pages=["tekst\n34\nčasopis","tekst\n35","36\ntekst","tekst\n37"]
    assert o.printed_run(pages)==["34","35","36","37"]
    assert o.printed_run(pages[:2]) is None
    assert o.printed_run([pages[0],"tekst",*pages[2:]]) is None
    assert o.printed_run([pages[0],"22\ntekst\n35",*pages[2:]]) is None
