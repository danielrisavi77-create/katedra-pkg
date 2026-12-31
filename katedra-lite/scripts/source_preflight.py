"""Offline gate before source-backed drafting. No network or generated claims."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import unicodedata

from context import atomic_write_text
from evidence_ingest import extract_records
from evidence_model import read_jsonl, stable_source_id, razrijesi_putanju_izvora


def norm(text):
    return " ".join(re.findall(r"[^\W_]+",unicodedata.normalize("NFC",str(text or "")).casefold()))


def matches_header(source, text):
    title = norm(source.get("naslov"))
    if not title or not re.search(r"(?<!\w)"+re.escape(title)+r"(?!\w)", norm(text)):
        return False
    doi = str(source.get("doi") or "").lower()
    if doi:
        observed = {x.rstrip(".,;") for x in re.findall(r"10\.\d{4,9}/[-a-z0-9._();/:]+",text.lower())}
        return observed == {doi}
    surname = norm(str(source.get("autor") or "").split(",")[0])
    year = str(source.get("godina") or "").strip()
    return bool(len(surname)>=3 and re.fullmatch(r"\d{4}[a-z]?",year)
                and " "+surname+" " in " "+norm(text)+" "
                and re.search(r"(?<!\d)"+year[:4]+r"(?!\d)",text))


def evidence_for(source, ledger, rows):
    sid=source["source_id"]
    ver=source.get("verification") or {}
    if (sid!=stable_source_id(source) or ver.get("status")!="verified" or
            ver.get("scope")!="identity" or source.get("blocking") or not ver.get("provider")
            or ver.get("mismatches") or ver.get("availability")!="available" or not all(source.get(k) for k in ("autor","naslov","godina"))):
        return "identity_required", []
    if not rows:
        return "missing_passages", []
    by_path=defaultdict(list)
    for r in rows:
        path=razrijesi_putanju_izvora(r.get("source_path"),ledger)
        if not path or not Path(path).resolve().is_relative_to(ledger.parent.parent.resolve()):
            return "missing_local_document", []
        by_path[path].append(r)
    if len(by_path)!=1:
        return "ambiguous_document", []
    path=next(iter(by_path))
    actual=extract_records(Path(path),sid,ledger_path=ledger)
    header="\n".join(r["text"] for r in actual if r["locator"]["page"]<=2)[:5000]
    if not matches_header(source,header):
        return "document_mismatch", []
    by_id={r["evidence_id"]:r for r in actual}
    ids=set()
    for r in rows:
        eid=r.get("evidence_id")
        if not eid or eid in ids or eid not in by_id or any(
                r.get(k)!=by_id[eid][k] for k in ("text","text_sha256","source_sha256","locator")):
            return "stale_evidence", []
        ids.add(eid)
    # A cover page containing just the citation is not a passage.
    metadata=set("doi isbn issn url https org www".split())
    for key in ("naslov","autor","godina","doi","url","izdavac","casopis"):
        metadata.update(norm(source.get(key)).split())
    def substantive(text):
        return len({word for word in norm(text).split() if word.isalpha()} - metadata)>=4
    usable=sorted(i for i in ids if substantive(by_id[i]["text"]))
    return ("ready",usable) if usable else ("missing_passages",[])


def preflight(kat):
    plan=json.loads((kat/"plan.json").read_text(encoding="utf-8"))
    refs=json.loads((kat/"izvori.json").read_text(encoding="utf-8"))
    if refs.get("alat")!="verify_sources" or refs.get("schema_version")!=1:
        raise ValueError("invalid verification report")
    sources={}
    aliases=defaultdict(set)
    for row in refs["izvori"]:
        sid=row["source_id"]
        if not sid or sid in sources:
            raise ValueError("duplicate or empty source id")
        sources[sid]=row
        for key in ("source_id","url","doi","unos"):
            if row.get(key):
                aliases[str(row[key]).strip()].add(sid)
    ledger=kat/"evidence.jsonl"
    groups=defaultdict(list)
    for row in read_jsonl(ledger):
        groups[row["source_id"]].append(row)
    checks={}
    sections=[]
    missing=[]
    for chapter in plan["poglavlja"]:
        for section in chapter["potpoglavlja"]:
            name=str(section["broj"])
            wanted=section.get("izvori")
            if not isinstance(wanted,list) or not wanted:
                missing.append(dict(section=name,reason="no_planned_sources"))
                continue
            ids=[]
            for pos, ref in enumerate(wanted):
                found=aliases[str(ref).strip()]
                if len(found)!=1:
                    missing.append(dict(section=name,position=pos+1,reason="unknown_or_ambiguous_source"))
                    continue
                sid=next(iter(found))
                if sid not in checks:
                    state, passages=evidence_for(sources[sid],ledger,groups[sid])
                    checks[sid]=dict(status=state,evidenceIds=passages)
                if checks[sid]["status"]!="ready":
                    missing.append(dict(section=name,sourceId=sid,reason=checks[sid]["status"]))
                else:
                    ids.append(sid)
            sections.append(dict(section=name,sourceIds=ids))
    if not sections:
        missing.append(dict(reason="empty_plan"))
    return dict(ready=not missing,sections=sections,sources=checks,blocked=missing)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kat",type=Path,default=Path(".katedra"))
    args=p.parse_args()
    try:
        result=preflight(args.kat.resolve())
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as err:
        result=dict(ready=False,blocked=[dict(reason="invalid_preflight_input",error=type(err).__name__)])
    atomic_write_text(str(args.kat/"source_preflight.json"),json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(dict(ready=result["ready"],blocked=len(result["blocked"]))))
    raise SystemExit(0 if result["ready"] else 1)
