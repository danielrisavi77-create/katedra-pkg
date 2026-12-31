"""Reconcile local, DOI-free catalogue suggestions. No lookup and no verification.

python catalog_links.py DISCOVERY_JSON CACHE_DIRECTORY OUTPUT_JSON

Only a unique candidate with an identical cached record for this work and
source ID can pass. A work-level Open Library entry can veto a suggestion but
never supplies a link. The output is separate from the manuscript and registry.
"""
import argparse
from collections import defaultdict, Counter
from datetime import datetime
import json
from pathlib import Path
import re
import unicodedata


FILES = {"openalex": "openalex.json", "openaire": "openaire.json", "openlibrary": "books.json"}
URLS = {
    "openalex": r"https://openalex\.org/W[1-9][0-9]*",
    "openaire": r"https://explore\.openaire\.eu/search/publication\?articleId=[a-zA-Z0-9_]+::[a-fA-F0-9]{32}",
}
KEYS = ("title", "authors", "year", "provider", "url", "doi", "checkedAt")


def canonical(value):
    """Retain accents, punctuation, and word order."""
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).lower().split())


def title_key(value):
    title = canonical(value).replace("–", "-").replace("—", "-")
    return re.sub(r"\s+:", ":", title)


def author_list(value):
    """Compare complete names in order, never expand initials or drop coauthors."""
    if not isinstance(value, str) or re.search(r"\b(?:i dr|i sur|et al)\b|…", value, re.I):
        return ()
    result = []
    for group in re.split(r"\s*;\s*|\s+(?:i|and|&)\s+", value.strip()):
        pieces = [canonical(s) for s in group.split(",")]
        if len(pieces) == 1:
            names = pieces
        elif len(pieces) % 2 == 0 and all(pieces):
            names = [first+" "+last for last, first in zip(pieces[::2], pieces[1::2])]
        else:
            return ()
        for name in names:
            words = re.findall(r"[^\W\d_]+", name)
            if (not re.fullmatch(r"[^\W\d_][^\d_]*", name) or len(words)<2
                    or len(words[0])<2 or len(words[-1])<2
                    or re.search(r"[^\w .'’–-]", name)):
                return ()
            result.append(name)
    return tuple(result)


def allowed(c):
    if (not all(isinstance(c.get(k), str) for k in KEYS)
            or c["doi"] or c["provider"] not in URLS
            or not re.fullmatch(URLS[c["provider"]], c["url"])):
        return False
    try:
        checked = datetime.fromisoformat(c["checkedAt"].replace("Z", "+00:00"))
        return checked.tzinfo is not None
    except ValueError:
        return False


def reconcile(discovery, caches):
    by_key = defaultdict(list)
    by_title = defaultdict(set)
    by_url = defaultdict(set)
    for provider in FILES:
        for record in caches[provider]:
            if record["provider"] != provider:
                raise ValueError("unexpected provider in catalogue cache")
            by_key[record["work"], record["id"]].append(record)
            metadata = tuple(record.get(k) for k in KEYS if k != "checkedAt")
            by_url[record["url"]].add(metadata)
            # Punctuation differences can identify a competing edition, never
            # establish a positive match.
            words = tuple(re.findall(r"[^\W_]+", canonical(record["title"])))
            by_title[words].add(record["url"])

    keys = Counter((s["work"],s["id"]) for s in discovery)
    links = []
    for s in discovery:
        key = s["work"], s["id"]
        if (s.get("reason")!="registry_required" or s.get("status")!="review"
                or keys[key]!=1 or any(s.get(k) for k in ("url","doi","urlOrDoi"))
                or len(s.get("candidates") or [])!=1):
            continue
        c = s["candidates"][0]
        if not allowed(c):
            continue
        if not any(all(r.get(k)==c[k] for k in KEYS) for r in by_key[key]):
            continue
        words = tuple(re.findall(r"[^\W_]+", canonical(s["title"])))
        authors = author_list(s["authors"])
        if (len(words)<3 or by_title[words]!={c["url"]} or len(by_url[c["url"]])!=1
                or title_key(s["title"])!=title_key(c["title"])
                or not authors or authors!=author_list(c["authors"])
                or not re.fullmatch(r"[12]\d{3}",c["year"]) or s["year"]!=c["year"]):
            continue
        # A longer variant of the same title (subtitle or edition statement)
        # in this query is not silently discarded.
        if any(other["url"]!=c["url"] and (
                title_key(other["title"]).startswith(title_key(c["title"])+" ")
                or title_key(other["title"]).startswith(title_key(c["title"])+":"))
               for other in by_key[key]):
            continue
        links.append({**{k:s[k] for k in ("work","id","title","authors","year")},
                      **{k:c[k] for k in ("url","provider","checkedAt")},
                      "catalogTitle":c["title"], "catalogAuthors":c["authors"], "catalogYear":c["year"]})
    return links


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("discovery", type=Path)
    parser.add_argument("cache_directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--editions", type=Path)
    parser.add_argument("--manuscripts", type=Path)
    args = parser.parse_args()
    discovery = json.loads(args.discovery.read_text(encoding="utf-8"))
    caches = {provider:json.loads((args.cache_directory/file).read_text(encoding="utf-8"))
              for provider,file in FILES.items()}
    links = reconcile(discovery,caches)
    if args.editions and args.manuscripts:
        from book_editions import edition_link
        editions=json.loads(args.editions.read_text(encoding="utf-8"))
        venues={(f.name,s["id"]):s.get("venue") or "" for f in args.manuscripts.glob("*.json")
                for s in json.loads(f.read_text(encoding="utf-8"))["sources"]}
        links.extend(link for row in discovery if (link:=edition_link(
            row,venues.get((row["work"],row["id"]),""),editions)))
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_text(json.dumps(links,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"registryRequired":sum(s.get("reason")=="registry_required" for s in discovery),
                      "suggestions":len(links),"providers":Counter(c["provider"] for c in links)}))


if __name__=="__main__":
    main()
