#!/usr/bin/env python3
"""Offline, non-authoritative locator and claim triage. No result certifies support."""
from __future__ import annotations

import argparse
from functools import lru_cache
import json
import re
import sys
import unicodedata
from pathlib import Path

if __package__:
    from .evidence_ingest import _printed_labels
    from .paraphrase_review import paraphrase_reasons
    from .numeric_context import numeric_reasons
else:
    from evidence_ingest import _printed_labels
    from paraphrase_review import paraphrase_reasons
    from numeric_context import numeric_reasons


_YEAR = re.compile(r"(?<![\w/])(?:[12]\d{3}[a-z]?|b\.\s*g\.)(?!\w)", re.I)
_PAREN = re.compile(r"\(([^()\n]{1,800})\)")
_NN = re.compile(r"\bNN\s*(\d+\s*/\s*\d+)", re.I)
_SPAN = r"\d{1,5}(?:\s*[-–—]\s*\d{1,5})?"
_SERIES = rf"{_SPAN}(?:\.?\s*(?:,|\bi\b|\bte\b|\band\b)\s*{_SPAN})*"
_LOC = re.compile(
    rf"\b(?P<kind>pdf(?:\s*(?:str\.?|pp?\.))?|str(?:anice?)?\.?|pp?\.|"
    rf"čl(?:anak|anka|anku|anci)?\.?|art(?:icle|ikel|icles)?\.?)\s*[:,]?\s*(?P<nums>{_SERIES})(?!\d)", re.I)
_ART = re.compile(
    r"(?im)^[ \t]*(?:članak|article|artikel)[ \t]+(\d+[a-z]?|[ivxlcdm]+|first|premier)\b"
    r"(?![^\n]*\.{4})(?!\.?[ \t]+(?:mijenja|briše|dopunjuje|dodaje)\b)")
_ROMAN = re.compile(r"\b(?:čl\.|art\.|article)\s+([IVXLCDM]+(?:\s*(?:,|i|and)\s*[IVXLCDM]+)*)\b")
_TABLE = re.compile(r"\b(?:tablic[aeiu]|table)\s+(" + _SERIES + ")", re.I)
_MARK = re.compile(r"\[\s*(?:Page\s+)?(\d{1,5})\s*\]", re.I)
_NUM = re.compile(r"(?<!\w)[−-]?\d+(?:[ \xa0\u202f]\d{3}\b)*(?:[.,]\d+)?(?!\w)")
_RISKS = {
    "causal_claim": r"\b(?:uzrok(?:om| je)?\b|uzrokuj\w*|prouzroči\w*|uzrokova\w*|dove(?:o|la|lo|li) do|zbog toga je|causes?|caused by)\b",
    "universal_claim": r"\b(?:svi|svaka|svaki|svako|sve bez iznimke|uvijek|nikad[ae]?|nitko|always|never|everyone)\b",
    "strong_inference": r"\b(?:dokazuje|dokazano|jamči|nužno slijedi|nedvojbeno|proves?|guarantees?)\b",
    "frequency_claim": r"\b(?:često|u pravilu|uglavnom|većina|najčešće|typically|often|most)\b",
}


def _norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def _citations(text, source, *, matched=None):
    """Match edition and author together. Inherit the author in bundled years."""
    year = _norm(str(source.get("year", ""))).replace(" ", "")
    authors = source.get("authors") or ""
    if isinstance(authors, list):
        authors = authors[0] if authors else ""
    # Institutional bibliographies often define an acronym or domain followed
    # by its full name. Only expand an alias explicitly given in the byline.
    alias = re.fullmatch(r"([A-ZČĆĐŠŽ]{2,20}|[\w-]+(?:\.[\w-]+)+)\s+\(([^()]{3,160})\)", str(authors).strip())
    names = [_norm(str(authors).split(",")[0])]
    if alias:
        names = [_norm(v) for v in alias.groups()]
    author = names[0]
    def names_author(value):
        return any(re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w)", _norm(value)) for v in names if v)
    title = _norm(source.get("title") or "")
    calls = []
    count = 0
    for m in _PAREN.finditer(text):
        body = m[1]
        dates = []
        for candidate in _YEAR.finditer(body):
            # A four-digit page following a colon or page marker is not a new edition.
            if dates:
                between = body[dates[-1].end():candidate.start()].strip()
                if re.fullmatch(r"[,:]|.*(?:str\.|pdf|pp?\.|[-–—])", between, re.I):
                    continue
            dates.append(candidate)
        prefix = text[max(0, m.start()-100):m.start()].strip()
        name = ""
        for j, dt in enumerate(dates):
            left = body[dates[j-1].end() if j else 0:dt.start()].strip(" ,;:")
            if not j:
                name = left or prefix
            elif re.search(r"(?:^|[,;])\s*[\w-]+(?:\.[\w-]+)*\.[a-zA-Z]{2,}$", left) and re.search(r"[a-zA-Z]",left):
                # A following domain is a new corporate author. Never inherit
                # the previous author across the URL's internal periods.
                name = re.split("[,;]",left)[-1].strip()
            elif author and names_author(left):
                name = left
            elif re.search(r"(?:^|[,;]|\bi\b)\s*[A-ZČĆŠĐŽ][^\d.,;]{1,70}$", left):
                name = left
            count += 1
            if dt[0].lower().replace(" ", "") != year:
                continue
            if author and not names_author(name):
                continue
            tail = body[dt.end():dates[j+1].start() if j+1 < len(dates) else None]
            # Dot after the year is common in Croatian citations: 2020.: 15.
            tail = re.sub(r"^\s*\.(?=\s*:)", "", tail)
            if j+1 < len(dates):
                # Remove the next byline, including a domain name, without
                # consuming any locator belonging to this author.
                tail = re.sub(r"[,;]\s*[\w-]+(?:\.[\w-]+)+,\s*$", "", tail)
            if not tail.strip(" ,;:") and not j:
                before = re.search(r"(?i)\b(?:čl(?:anku|anka|anak)?\.|članku|članka|članak|str\.)\s*\d+[^()]{0,100}$", prefix)
                if before:
                    tail = before[0].split(" Zakona")[0]
            tail = re.sub(r"(?:[,;]|\bi\b)\s*[A-ZČĆŠĐŽ][^\d.,;]{1,70},\s*$", "", tail)
            nn = _NN.search(tail)
            if nn and _NN.search(title) and _norm(nn[0]).replace(" ", "") not in title.replace(" ", ""):
                continue
            month = re.search(r"\b\d{1,2}\.\s+[a-zčćžšđ]{3,}\b", tail)
            if month and re.search(r"\b\d{1,2}\.\s+[a-zčćžšđ]{3,}\s+\d{4}", title) and _norm(month[0]) not in title:
                continue
            tail = re.sub(r"(?:,|\bi\b)\s*[A-ZČĆŠĐŽ][\w’ -]+ i sur\.,?\s*$", "", tail)
            call = re.sub(r"\s+i$", "", tail.strip(" ,;:"))
            if matched is not None and author and not call and (left or j or any(
                    re.search(r"(?<!\w)" + re.escape(v) + r"$", _norm(prefix)) for v in names)):
                matched.append(m.span())
            calls.append(call)
    if not count:
        # Stand-alone locator (including author-free excerpts passed by a caller).
        calls = [m[0] for m in _LOC.finditer(text)]
        calls += [m[0] for m in _ROMAN.finditer(text)]
    return list(dict.fromkeys(filter(None, calls))), count


def _requests(call):
    call = _NN.sub("", call).strip(" ,:")
    if re.fullmatch(r"(?:podnožje|uvod),\s*"+_SPAN, call, re.I):
        call = call.split(",", 1)[1].strip()
    if re.match(r"^\d+(?:$|\s*[-–—,]|\s+i\s+)", call):
        call = "str. " + call
    for roman in _ROMAN.finditer(call):
        for label in re.findall("[IVXLCDM]+", roman[1]):
            yield "article", label
    for m in _LOC.finditer(call):
        key = m["kind"].casefold()
        kind = "pdf" if key.startswith("pdf") else "article" if key.startswith(("čl", "art")) else "printed"
        for span in re.finditer(_SPAN, m["nums"]):
            nums = [int(x) for x in re.findall(r"\d+", span[0])]
            if nums[-1] < nums[0] or nums[-1]-nums[0] > 100:
                yield kind, None
            else:
                for n in range(nums[0], nums[-1]+1):
                    yield kind, n


def _structured_html(call, raw, metadata, title):
    """Use literal headings, quoted strings, and bounded blocks, never the full page."""
    label = _norm(call)
    if label in {"sinopsis", "opis", "opis filma", "synopsis", "description"}:
        # Descriptions must occur in the visible text. Do not quote metadata alone.
        for key in ("description", "og:description"):
            desc = metadata.get(key)
            if isinstance(desc, str) and len(desc) >= 50:
                anchor = raw.find(desc[:50])
                if anchor >= 0:
                    return [raw[anchor:].split("\n", 1)[0][:1800]]
        # A catalogue entry can have a single isolated prose block between fields.
        prose = [x for x in raw.splitlines() if len(x) >= 190 and re.search(r"[.!?]", x)]
        if len(prose) == 1 and len(re.findall(r"(?m)^[^\n]{2,45}:\s*$", raw)) >= 2:
            return [prose[0][:1800]]
    issue = re.search(r"\b(?:priopćenje|broj|issue)\s+(\d+(?:\.\d+)+)", label)
    if issue:
        anchors = list(re.finditer(rf"(?im)^[^\n]{{0,22}}(?:broj|number|issue)[^\d\n]{{0,10}}{re.escape(issue[1])}(?!\d)", raw))
        if len(anchors) == 1:
            return [raw[anchors[0].start():anchors[0].start()+1800]]
    points = re.search(r"\bt\.\s*(\d{1,3})[–—-](\d{1,3})\b", label)
    if points and 0 < int(points[2])-int(points[1]) < 10:
        rows = []
        for n in range(int(points[1]), int(points[2])+1):
            matches = list(re.finditer(rf"(?m)^{n}\. [^\n]{{15,}}", raw))
            if len(matches) != 1 or (rows and matches[0].start() != rows[-1].end()+1):
                return []
            rows.append(matches[0])
        return [r[0] for r in rows]
    if label.split(",")[0] in {"sažetak", "abstract", "preambula", "preamble"}:
        heading = "abstract|sažetak" if label in {"sažetak", "abstract"} else "preamble|preambula"
        hits = list(re.finditer(rf"(?im)^(?:{heading})[ \t]*$", raw))
        if hits:
            start = hits[-1].end()
            end = re.search(r"(?im)^(?:article|članak|references|bibliography|part)\b", raw[start:])
            return [raw[start:start+min(6000, end.start() if end else 1400)]]
    if label.startswith("odj"):
        blocks = []
        for m in re.finditer(r"\b\d+\.\d+\b", call):
            anchors = list(re.finditer(r"(?m)^"+re.escape(m[0])+r"[ \t]+\D", raw))
            if anchors:
                # The last occurrence follows any table of contents.
                start = anchors[-1].start()
                stop = re.search(r"(?m)^\d+\.\d+[ \t]", raw[start+1:])
                blocks.append(raw[start:start+min(2000, stop.start()+1 if stop else 2000)])
        if blocks:
            return blocks
    if "odlomci o člancima" in label:
        nums = re.findall(r"\d+", call)
        return [line[:1800] for line in raw.splitlines()
                if any(re.search(rf"\b(?:article|članak)\s+{n}\b", line, re.I) for n in nums)][:6]
    if "izrazom " in label:
        phrase = re.split("izrazom ", call, flags=re.I)[1]
        if len(phrase) > 10:
            return [l[:1800] for l in raw.splitlines() if _norm(phrase) in _norm(l)][:4]
    if "zaglavlje" in label and "izvor" in label:
        hits = list(re.finditer(r"(?im)^(?:source|izvor):", raw))
        if len(hits) == 1:
            return [raw[max(0, hits[0].start()-300):hits[0].end()+300]]
    if re.search(r"\b(?:uvod\w*|prv[ia]|završni)\b", label):
        # A transcription with explicit source boundaries takes precedence
        # over a separately published editorial abstract.
        body = re.search(r"(?ms)^Source\n(.{100,8000}?)^Source of [^\n]+", raw)
        if body:
            return [body[1][:900], body[1][-900:]] if "završni" in label else [body[1][:900]]
        if title and "prvi odlomak" in label:
            lead = re.split(r"\.\s", title, maxsplit=1)[0].strip()
            if len(lead) >= 8:
                pattern = re.escape(lead).replace(",", r"[ \t]*,")
                anchors = list(re.finditer(rf"(?im)^{pattern}[ \t]*$", raw))
                if anchors:
                    start = anchors[-1].end()
                    return [raw[start:start+700]]
        blocks = [m for m in re.finditer(r"(?m)^[^\n]{130,}$", raw) if re.search(r"[.!?]", m[0])]
        if "završni" in label:
            end = re.search(r"(?im)^(?:read more|pročitaj više|related articles)$", raw)
            before = [m for m in blocks if end and 0 <= end.start()-m.end() < 5]
            return [m[0][:1800] for m in before]
        if len(blocks) >= 2 and blocks[1].start()-blocks[0].end() < 160:
            return [raw[blocks[0].start():min(blocks[0].start()+1800, blocks[1].end())]]
    return []


def _secondary_locator(call, raw, pages, reasons, physical, metadata, title):
    """Lower-confidence anchors: table captions, named sections and scene IDs."""
    if not pages:
        anchored = _structured_html(call, raw, metadata, title)
        if anchored:
            reasons.append("secondary_anchor")
            return anchored
    patterns = []
    table = _TABLE.search(call)
    if table:
        for _, n in _requests("str. " + table[1]):
            if n is not None:
                patterns.append(rf"(?im)^\s*(?:tablica|table)\s+{n}(?!\d)")
    else:
        section = re.sub(r"^(?:odjeljak|odlomak|section)\s+", "", call, flags=re.I)
        # Match literal labels rather than guessing translations or page offsets.
        for term in re.split(r", | i | te |[–—]", section):
            term = term.strip(" .")
            if re.fullmatch(r"[a-zA-Z]\d+[a-z]?", term):
                patterns.append(r"(?m)^\s*" + re.escape(term) + r"\s*$")
            elif len(term) >= 3:
                patterns.append(r"(?im)^\s*" + re.escape(term) + r"(?!\w)")
    results = []
    for pattern in patterns[:10]:
        for index, content in enumerate(pages or [raw], 1):
            match = re.search(pattern, content)
            if match:
                if pages:
                    physical.append(index)
                results.append(content[match.start():match.start()+1800])
                break
    reasons.append("secondary_anchor" if results else "unparsed_locator")
    return results


@lru_cache(maxsize=4)
def _margin_labels(pages):
    """Also recognise alternating page numbers alongside a running title."""
    labels = _printed_labels(pages)
    options = [{label} if label else set() for label in labels]
    edges = [page.strip().splitlines() for page in pages]
    for side in (0, -1, -2, 1):
        nums = []
        for lines in edges:
            visible = [s for s in lines if s.strip()]
            line = visible[side].strip() if -len(visible) <= side < len(visible) else ""
            # Also handle page n/total and mirrored running titles in periodicals.
            series = re.search(rf"(?:^|\s)(\d{{1,4}})/{len(pages)}$", line)
            if series:
                line = series[1]
            if side in (0, -1):
                matches = re.findall(r"^([1-9]\d{0,3})(?:\s{2,}|\s(?=[A-Z])|$)|\s{2,}([1-9]\d{0,3})$", line)
            else:
                matches = re.findall(r"^([1-9]\d{0,3})()$", line)
            nums.append({int(a or b) for a, b in matches})
        for i in range(len(nums)-2):
            for first in nums[i]:
                if first+1 in nums[i+1] and first+2 in nums[i+2]:
                    for j in range(3):
                        options[i+j].add(str(first+j))
    # Number in the outer side margin instead of header/footer. Require a
    # run of five and a wide gutter, to avoid dates and ordinary numbered lists.
    sides = [{int(n) for n in re.findall(r"(?m)^(\d{1,4})(?= {10,})", page)
              if n} for page in pages]
    for i, page in enumerate(pages):
        sides[i].update(int(n) for n in re.findall(r"(?m)(?<= {10})(\d{1,4})[ \t]*$", page))
    for i in range(len(sides)-4):
        for first in sides[i]:
            if all(first+j in sides[i+j] for j in range(1, 5)):
                for j in range(5):
                    options[i+j].add(str(first+j))
    resolved = [next(iter(c)) if len(c) == 1 else None for c in options]
    return resolved, {i for i, val in enumerate(resolved) if val and not labels[i]}


def _passages(call, document, reasons, physical, title):
    pages = document.get("pages") or []
    raw = document.get("text") or ""
    requests = list(dict.fromkeys(_requests(call)))
    if not requests:
        return _secondary_locator(call, raw, pages, reasons, physical, document.get("metadata") or {}, title)
    sections = []
    if re.search(r"\b(?:tablic[aeiu]|table|t\.|bilj\.)", call, re.I):
        reasons.append("subdivision_needs_review")
    labels = None
    inferred = set()
    for kind, n in requests:
        if n is None:
            reasons.append("invalid_range")
            continue
        if kind == "article":
            if not raw:
                raw = "\n".join(pages)
            headings = list(_ART.finditer(raw))
            hits = []
            for j, heading in enumerate(headings):
                label = heading[1].upper()
                if label in ("FIRST", "PREMIER"):
                    label = "1"
                if label != str(n):
                    continue
                stop = headings[j+1].start() if j+1 < len(headings) else None
                section = raw[heading.end():stop].strip(" .:\n\t")
                if section:  # bare navigation links immediately followed by another heading
                    hits.append(section)
            if not hits and re.search(rf"(?im)^section {n}\s*$", raw):
                # HTML rendering of a single numbered legislative section.
                parts = list(re.finditer(rf"(?m)^{n}[ \t]+[^\n]{{2,160}}\n(?=\(1\))", raw))
                if len(parts) == 1:
                    reasons.append("section_instead_of_article")
                    start = parts[0].end()
                    end = re.search(r"(?m)^\d+ [^\n]+\n\(1\)|^Back to top$", raw[start:])
                    hits.append(raw[start:start+end.start() if end else start+8000])
            if len(hits) != 1:
                reasons.append("ambiguous_article" if hits else "article_not_found")
                continue
            sections.append(hits[0])
            if re.search(r"\bizmijenjen\w*", call, re.I):
                reasons.append("amendment_needs_review")
            if re.search(r"\b(?:st\.|stavak|t\.|točk)", call, re.I):
                reasons.append("subdivision_needs_review")
            continue
        if kind == "pdf":
            index = n-1
            if not 0 <= index < len(pages):
                reasons.append("pdf_page_not_found")
                continue
        elif pages:
            if labels is None:
                explicit = (document.get("metadata") or {}).get("page_labels")
                labels = ([str(x) for x in explicit] if isinstance(explicit, list)
                          and len(explicit) == len(pages) else None)
                if labels is None:
                    labels, inferred = _margin_labels(tuple(pages))
                    if (document.get("ocr") or {}).get("engine")=="tesseract":
                        if __package__:
                            from .scan_ocr import printed_run
                        else:
                            from scan_ocr import printed_run
                        run=printed_run(pages)
                        if run and all(a is None or a==b for a,b in zip(labels,run)):
                            labels,inferred=run,set(range(len(run)))
            hits = [i for i, label in enumerate(labels) if label == str(n)]
            # Unnumbered opening leaf followed by 2–5. This is a lead, not a certified page.
            if (not hits and n == 1 and len(labels) >= 5 and not labels[0]
                    and labels[1:5] == ['2','3','4','5'] and not explicit):
                hits = [0]
                reasons.append("inferred_opening_leaf")
            if not hits:
                # A single OCR gap between two consecutive runs, never extrapolate.
                hits = [i for i in range(2, len(labels)-2) if labels[i] is None
                        and all(labels[i+d] == str(n+d) for d in (-2, -1, 1, 2))]
                if hits:
                    reasons.append("bracketed_page_gap")
            if len(hits) != 1:
                reasons.append("ambiguous_printed_page" if hits else "printed_page_not_found")
                continue
            index = hits[0]
            if index in inferred:
                reasons.append("running_margin_label")
        else:
            hits = [m for m in _MARK.finditer(raw) if m[1] == str(n)]
            if not hits:
                reasons.append("printed_page_not_found")
                continue
            # Bracketed HTML page anchors are also used for notes. Never certify them.
            reasons.append("html_page_marker")
            for anchor in hits[:4]:
                stop = _MARK.search(raw, anchor.end())
                sections.append(raw[anchor.end():stop.start() if stop else None].strip())
            continue
        if not pages[index].strip():
            reasons.append("empty_page")
            continue
        physical.append(index+1)
        page = pages[index]
        # A page label is not evidence for a quantity in the claim.
        if kind == "printed":
            page = re.sub(rf"^\s*{n}\s*\n|\n\s*{n}\s*$", "", page.strip())
        sections.append(page)
    return sections


def _numbers(s):
    return {re.sub(r"\s+", "", m[0]).replace(",", ".").replace("−", "-")
            for m in _NUM.finditer(s)}


def _percentages(s):
    out = set()
    for m in _NUM.finditer(s):
        if re.match(r"\s*(?:%|posto\b|percent\b)", s[m.end():m.end()+24], re.I):
            out.update(_numbers(m[0]))
    return out


def _negative(s):
    return bool(re.search(r"\b(?:ne|nije|nisu|nema|neće|nećeš|never|not|no)\b", s, re.I))


def _words(s):
    return set(re.findall(r"[^\W\d_]{5,}", _norm(s)))


def _excerpt(sections, claim):
    """Select a bounded search hint. A high score is not a semantic judgement."""
    words, nums = _words(claim), _numbers(claim)
    best = (-1, "")
    for part in sections:
        # Keep the original contiguous slice for independent verification.
        for i in range(0, len(part), 400):
            window = part[i:i+580]
            score = len(words & _words(window)) + 3*len(nums & _numbers(window))
            if score > best[0]:
                best = (score, window)
    return best


def audit_passage(text: str, source: dict, document: dict, *, candidates=None) -> dict:
    """Return local evidence hints for one paragraph and one source. Read-only."""
    document = document or {}
    reasons, physical, sections = [], [], []
    calls, count = _citations(text, source)
    if not calls:
        reasons.append("citation_not_matched" if count else "missing_locator")
    if not (document.get("text") or "").strip() and not any(document.get("pages") or []):
        reasons.append("missing_document")
    else:
        for call in calls:
            sections.extend(_passages(call, document, reasons, physical, source.get("title") or ""))
    claim = _PAREN.sub(lambda m: "" if _YEAR.search(m[1]) or _LOC.search(m[1]) else m[0], text)
    claim = _LOC.sub("", claim)
    if count > 1:
        reasons.append("multiple_citations")
    for code, pattern in _RISKS.items():
        if re.search(pattern, claim, re.I):
            reasons.append(code)
    observed = _numbers("\n".join(sections))
    missing = sorted(_numbers(claim)-observed)
    if missing and sections:
        reasons.append("numbers_not_found")
    if candidates is not None:
        candidates.extend(sections)
    score, raw_excerpt = _excerpt(sections, claim)
    excerpt = " ".join(raw_excerpt.split())
    reasons.extend(numeric_reasons(claim, excerpt))
    reasons.extend(paraphrase_reasons(claim, excerpt))
    rates = _percentages(claim)
    if rates and sections and rates - _percentages("\n".join(sections)):
        reasons.append("percentage_context_not_found")
    if (_words(claim) & _words(excerpt) and _negative(claim) != _negative(excerpt)):
        reasons.append("possible_negation_mismatch")
    if sections and score <= 0:
        reasons.append("no_lexical_overlap")
    status = "unresolved" if not excerpt else "review" if reasons else "located"
    return dict(status=status, locator="; ".join(calls), reasons=list(dict.fromkeys(reasons)),
                excerpt=excerpt, raw_excerpt=raw_excerpt, physical_pages=list(dict.fromkeys(physical)),
                missing_numbers=missing if sections else [], semantic_verified=False,
                source_id=source.get("id"), sha256=document.get("sha256"), url=document.get("url"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, help="JSON object or array (default stdin)")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8") if args.input else sys.stdin.read())

        def run(row):
            return audit_passage(row["text"], row["source"], row["document"])

        result = [run(row) for row in data] if isinstance(data, list) else run(data)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
