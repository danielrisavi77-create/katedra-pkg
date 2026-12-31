"""Look up candidate DOI metadata in Crossref. The returned rows still require matching."""
import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote

from crossref_snapshot import API, read
from discover_crossref import candidate, save


def corroborate(rows, existing, cache, out):
    cache.mkdir(parents=True, exist_ok=True)
    records = {c["doi"].lower(): c for c in existing if c.get("provider") == "crossref" and c.get("doi")}
    result = []
    failed = set()
    stop = False
    for row in rows:
        for hit in row["candidates"]:
            doi = (hit.get("doi") or "").lower()
            if hit["provider"] not in ("openalex", "openaire") or not re.fullmatch(r"10\.\d{4,9}/[-a-z0-9._();/:]+", doi):
                continue
            if doi in failed:
                continue
            if doi not in records:
                path = cache / (hashlib.sha256(doi.encode()).hexdigest()+".json")
                if path.exists():
                    records[doi] = json.loads(path.read_text(encoding="utf-8"))
                elif not stop:
                    try:
                        raw = read(API + "/" + quote(doi, safe=""))
                        # Some proxies do not route encoded slashes to the works endpoint.
                        # A refusal raises and stops the entire collector, including retries.
                        if raw is None and all(part not in ("", ".", "..") for part in doi.split("/")):
                            raw = read(API + "/" + quote(doi, safe="/"))
                    except RuntimeError:
                        stop = True
                        break
                    if not raw or str(raw.get("DOI")).lower() != doi:
                        failed.add(doi)
                        continue
                    records[doi] = dict(raw=raw, checkedAt=datetime.datetime.now(datetime.timezone.utc).isoformat())
                    save(path, records[doi])
            if doi in records:
                doc = records[doi]
                if str(doc["raw"].get("DOI")).lower() != doi:
                    continue
                c = candidate(doc["raw"], doc["checkedAt"], row["work"], row["id"])
                if c:
                    result.append(c)
    save(out, result)
    return result


if __name__ == "__main__":
    discovery, crossref, cache, out = map(Path, sys.argv[1:])
    print(len(corroborate(json.loads(discovery.read_text(encoding="utf-8")), json.loads(crossref.read_text(encoding="utf-8")), cache, out)))
