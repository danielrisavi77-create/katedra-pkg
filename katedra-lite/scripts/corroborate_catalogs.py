"""Reconcile previously unresolved titles across independently collected catalogue exports."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
from catalog_links import allowed, author_list
from literature_discovery import norm


def match(source, candidates):
    title=norm(source["title"])
    authors=author_list(source["authors"])
    if len(title)<16 or len(title.split())<3 or not authors or not re.fullmatch(r"\d{4}",source["year"]):
        return
    selected={}
    for c in candidates:
        other=norm(c["title"])
        if source["year"]!=str(c.get("year")) or other!=title:
            continue
        if c.get("doi"):
            return
        if c["provider"] not in ("openalex","openaire"):
            continue
        if not allowed(c) or author_list(c["authors"])!=authors:
            return
        selected[c["url"]]=c
    providers={c['provider'] for c in selected.values()}
    if not selected or len(selected)!=len(providers):
        return
    # When a second provider agrees, prefer the direct OpenAlex work identifier.
    hit=min(selected.values(),key=lambda c:c["provider"]!="openalex")
    return dict(provider=hit["provider"],url=hit["url"],checkedAt=hit["checkedAt"],
                catalogTitle=hit["title"],catalogYear=hit["year"],catalogAuthors=hit["authors"],
                corroboratingUrls=sorted(selected))


def process(rows, catalogs):
    index=defaultdict(list)
    for path in catalogs:
        for c in json.loads(path.read_text(encoding="utf-8")):
            index[c["work"],c["id"]].append(c)
    results=[]
    for row in rows:
        key=row["work"],row["id"]
        if row["status"]!="review" or row["discoveryReason"] not in ("registry_required","multiple_identities"):
            continue
        if any(c.get("doi") for c in row["suggestions"]):
            continue
        result=match(row["original"],index[key])
        if result:
            results.append(dict(result,work=key[0],id=key[1],original=row["original"]))
    return results


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repairs",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("catalogs",type=Path,nargs="+")
    args=p.parse_args()
    matches=process(json.loads(args.repairs.read_text(encoding="utf-8")),args.catalogs)
    args.out.write_text(json.dumps(matches,ensure_ascii=False,indent=2), encoding="utf-8")
    print(len(matches))
