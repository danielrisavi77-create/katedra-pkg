from pathlib import Path
import sys
import json
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import source_preflight as gate


def setup_project(tmp_path):
    kat=tmp_path/".katedra"
    kat.mkdir()
    src=dict(autor="Horvat, Ana", godina="2020", naslov="Izbori u Europi", doi="10.1000/europe",
             verification=dict(scope="identity",status="verified",provider="crossref-doi",availability="available"))
    sid=src["source_id"]=gate.stable_source_id(src)
    path=tmp_path/"source.txt"
    path.write_text("Izbori u Europi\nAna Horvat 2020 DOI 10.1000/europe\n\nIzlaznost se povećala u ukupno tri zemlje.")
    ledger=kat/"evidence.jsonl"
    rows=gate.extract_records(path,sid,ledger)
    ledger.write_text("".join(json.dumps(r)+"\n" for r in rows))
    (kat/"izvori.json").write_text(json.dumps(dict(schema_version=1,alat="verify_sources",izvori=[src])))
    (kat/"plan.json").write_text(json.dumps(dict(poglavlja=[dict(potpoglavlja=[dict(broj="1.1",izvori=[sid])])])))
    return kat


@pytest.mark.parametrize("change",["text","document","plan","locator","missing","duplicate","unverified","fake_flag","other_doi"])
def test_before_writing(tmp_path,change):
    kat=setup_project(tmp_path)
    assert gate.preflight(kat)["ready"]
    report=kat/"izvori.json"
    r=json.loads(report.read_text())
    src=r["izvori"][0]
    ledger=kat/"evidence.jsonl"
    doc=tmp_path/"source.txt"
    if change=="text":
        ledger.write_text(ledger.read_text().replace("Izbori","Fake"))
    if change=="document":
        doc.write_text("Izmjena")
    if change=="plan":
        (kat/"plan.json").write_text('{"poglavlja":[]}')
    if change=="locator":src["verification"]["scope"]="locator"
    if change=="missing":ledger.unlink()
    if change=="duplicate":ledger.write_text(ledger.read_text()*2)
    if change=="unverified":src["verification"]["status"]="unverified"
    if change=="fake_flag":src.update(verified=True,verification={})
    if change=="other_doi":
        doc.write_text(doc.read_text().replace("europe","other"))
        ledger.write_text("".join(json.dumps(row)+"\n" for row in gate.extract_records(doc,src['source_id'],ledger)))
    report.write_text(json.dumps(r))
    assert not gate.preflight(kat)["ready"]


def test_cover_is_not_evidence(tmp_path):
    kat=setup_project(tmp_path)
    doc=tmp_path/"source.txt"
    doc.write_text(doc.read_text().split("\n\n")[0])
    sid=json.loads((kat/"izvori.json").read_text())["izvori"][0]["source_id"]
    ledger=kat/"evidence.jsonl"
    ledger.write_text("".join(json.dumps(row)+"\n" for row in gate.extract_records(doc,sid,ledger)))
    assert gate.preflight(kat)["blocked"][0]["reason"]=="missing_passages"


def test_cli(tmp_path):
    import subprocess
    kat=setup_project(tmp_path)
    for expected in [0,1]:
        if expected:
            (kat/"izvori.json").unlink()
        result=subprocess.run([sys.executable,gate.__file__,"--kat",str(kat)],capture_output=True)
        assert result.returncode==expected
        assert json.loads((kat/"source_preflight.json").read_text())["ready"]==(expected==0)
