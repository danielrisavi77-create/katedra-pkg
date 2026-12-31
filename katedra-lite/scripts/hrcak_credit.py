"""Report independent first-page bylines for Hrčak candidates, never relabel a catalogue.

The input snapshot store must be operator-selected. Keep the original catalogue
authors, separately expose all corroborated names in physical reading order,
and bind their verbatim excerpts to the original snapshot. A discrepancy can
be a catalogue typo. This does not certify publication identity or claims.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import unicodedata


def norm(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", value).casefold()))


def single_insertion(a, b):
    """Only allow one missing or extra character, not sound-alikes."""
    short, long = sorted((a, b), key=len)
    return (len(short) >= 5 and len(long) == len(short)+1 and
            any(long[:i]+long[i+1:] == short for i in range(len(long))))


def plausible_credit(label, actual):
    expected = norm(label).split()
    found = norm(actual).split()
    return (len(expected) == len(found) >= 2 and expected[:-1] == found[:-1]
            and (expected[-1] == found[-1] or single_insertion(expected[-1], found[-1])))


def byline_segments(header):
    # Whole byline lines only. Never take names from prose, references, or
    # a list of cited authors in the abstract. Permit a line of coauthors.
    for line in header.splitlines():
        stripped = line.strip()
        if not stripped or len(stripped) > 160:
            continue
        parts = re.split(r"\s*(?:[,;•]|\s[/&]\s|\s(?:i|and)\s)\s*", stripped)
        for part in parts:
            name = part.strip(" *†‡¹²³⁴⁵⁶⁷⁸⁹0123456789")
            name = re.sub(r"^(?:(?:prof|doc)\.\s*)?(?:dr|mr)\.\s*sc\.\s+", "", name, flags=re.I)
            if re.fullmatch(r"[^\W\d_]+(?:[- ’'‐‑]+[^\W\d_]+){1,6}", name):
                yield name


def document_credit(row, doc):
    if not isinstance(doc, dict) or row.get("provider") != "hrcak" or doc.get("kind") != "PDF":
        return {}
    landing, url = row.get("url") or "", doc.get("url") or ""
    if (not re.fullmatch(r"https://hrcak\.srce\.hr/[1-9]\d*", landing)
            or not re.fullmatch(r"https://hrcak\.srce\.hr/file/[1-9]\d*", url)
            or doc.get("landingPage") != landing or doc.get("evidenceUrl") != url):
        return {}
    pages, text = doc.get("pages"), doc.get("text")
    if (not isinstance(pages, list) or not pages or not all(isinstance(p, str) for p in pages)
            or not isinstance(text, str) or text != "\f".join(pages)
            or hashlib.sha256(text.encode()).hexdigest() != doc.get("textSha256")
            or not re.fullmatch("[0-9a-f]{64}", doc.get("sha256") or "")):
        return {}
    header = re.split(r"(?im)^\s*(?:sažetak|sažet[a-z]+|abstract|summary|uvod|introduction|literatura|references)\b",
                      pages[0][:2400], maxsplit=1)[0]
    title = norm(row.get("title") or "")
    labels = [x.strip() for x in (row.get("authors") or "").split(";")]
    if (len(title) < 12 or title not in norm(header) or not all(labels)
            or len(set(map(norm, labels))) != len(labels) or len(labels) > 12):
        return {}
    found, seen = [], set()
    for name in byline_segments(header):
        matches = [label for label in labels if plausible_credit(label, name)]
        if len(matches) > 1:
            return {}
        if matches:
            label = matches[0]
            if label in seen and norm(name) in map(norm, found):
                continue  # The correspondence address may repeat a byline name.
            if label in seen or norm(name) in title:
                return {}
            seen.add(label)
            found.append(name)
    if len(found) != len(labels):
        return {}
    # Do not let a near-match be the only corroboration for one byline.
    changed = [name for name in found if norm(name) not in set(map(norm, labels))]
    if changed and (len(changed) != 1 or len(labels) < 2):
        return {}
    return {"documentAuthors": "; ".join(" ".join(n.split()) for n in found),
            "documentAuthorProof": {"page": 1, "excerpts": found, "sha256": doc["sha256"],
                                    "textSha256": doc["textSha256"], "url": url}}


def annotate(rows, docs):
    output = []
    for row in rows:
        clean = {k: v for k, v in row.items() if k not in ("documentAuthors", "documentAuthorProof")}
        output.append({**clean, **document_credit(clean, docs.get(row.get("url")))})
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", required=True, type=Path)
    parser.add_argument("--documents", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = annotate(json.loads(args.candidates.read_text(encoding="utf-8")),
                      json.loads(args.documents.read_text(encoding="utf-8")))
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(args.out)
