"""Conservative identity checks on independently obtained local snapshots.

The caller, not the manuscript, supplies trusted documents and their original
byte digests. Extracted text cannot be rehashed to authenticate the original
bytes. No network, manuscript review flags, or inference about claim support.
"""
from scholarly_edition import scholarly_edition

import hashlib
import json
import html
from datetime import datetime
import re
import unicodedata
from urllib.parse import unquote, urlsplit

_DOI = re.compile(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I)
_ISSUE = re.compile(r"\b(?:NN|Narodne novine)\s*(?:br\.?)?\s*(\d+)\s*/\s*(\d{4}|\d{2})\b", re.I)
_YEAR = re.compile(r"\b(?:1[5-9]|20)\d\d\b")
_END = re.compile(r"(?:^|\n)\s*(?:abstract|sažetak|references|literatura|bibliography|popis literature)\b", re.I)
_VERSION = re.compile(r"\b(?:version|verzija|edition|izdanje)\s*[:.]?\s*(\d+(?:\.\d+)*)"
                      r"|\b(\d+)(?:st|nd|rd|th|\.)?\s+(?:edition|izdanje)\b", re.I)


def _string(value):
    return value.strip() if isinstance(value, str) else ""


def _norm(value):
    text = unicodedata.normalize("NFKC", html.unescape(value)).casefold()
    return " ".join(re.findall(r"[^\W_]+", text.replace("\xad", "")))


def _contains(phrase, text):
    return bool(phrase) and f" {phrase} " in f" {text} "


def _doi(value):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "",
                  unquote(value).lower()).strip()


def _is_url(value):
    try:
        parts = urlsplit(value)
        return bool(parts.scheme in ("https", "http") and parts.hostname and not parts.username)
    except ValueError:
        return False


def _authors(value):
    """Preserve full names and multi-word surnames, allowing either order."""
    if isinstance(value, list):
        return [forms for name in value for forms in _authors(name)]
    groups = []
    for group in re.split(r"\s*;\s*|\s+(?:&|and|i)\s+(?=[^,;]+,)", _string(value)):
        parts = group.split(",")
        if len(parts) % 2:
            groups.append({_norm(group)})
        else:
            for a, b in zip(parts[::2], parts[1::2]):
                groups.append({_norm(a+" "+b), _norm(b+" "+a)})
    return groups


def _versions(value):
    return {a or b for a, b in _VERSION.findall(value)}


_MONTHS = ("siječnja veljače ožujka travnja svibnja lipnja srpnja kolovoza "
           "rujna listopada studenoga prosinca").split()
_EN_MONTHS = ("January February March April May June July August September "
              "October November December").split()
_MONTH_RE = "|".join(_EN_MONTHS)
_REFERENCE = re.compile(r"(?im)^\s*(?:references|literatura|bibliography|popis literature)\b")


_WEEK = "ponedjeljak utorak srijedu četvrtak petak subotu nedjelju".split()
_SESSION = (r"zapisnik (\d{1,3})\. (redovite|izvanredne) sjednice senata "
            r"(sveučilišta u [\w-]+(?: [\w-]+){0,3}?)")
_CALENDAR = r"(\d{1,2})\. (\w+) (\d{4})\."


def _minutes(title, author, front):
    """Match the actual Croatian senate minutes cover, never agenda mentions."""
    citation = re.fullmatch(r"(?:(prijedlog|nacrt) )?" + _SESSION + ", " + _CALENDAR
                            + r"(?: \((prijedlog|nacrt)\))?", " ".join(title.casefold().split()))
    if not citation:
        return None
    cover = re.match(
        r"(?:(prijedlog|nacrt) )?" + _SESSION
        + r"(?: u \d+\. akademskoj godini \(\d{4}\./\d{4}\.\))? održane"
        + r"(?: u (\w+),)? " + _CALENDAR + r"(?: |$)", " ".join(front[:550].casefold().split()))
    if not cover:
        return {"error": "Na početku izostaje cjelovito zaglavlje zapisnika sjednice."}
    draft, number, kind, body, weekday, day, month, year = cover.groups()
    if month not in _MONTHS:
        return {"error": "Neprepoznat mjesec održavanja sjednice."}
    try:
        date = datetime(int(year), _MONTHS.index(month)+1, int(day))
    except ValueError:
        return {"error": "Nevaljan datum sjednice u zaglavlju."}
    if weekday and _WEEK[date.weekday()] != weekday:
        return {"error": "Datum i dan u tjednu u zapisniku se razlikuju."}
    if citation.group(2, 3, 4, 5, 6, 7) != (number, kind, body, day, month, year):
        return {"error": "Broj, vrsta, tijelo ili datum sjednice razlikuju se od navoda.",
                "conflict": True}
    return {"author": _norm(author) == "senat "+_norm(body), "date": date.date().isoformat(),
            "editionAmbiguous": draft != (citation[1] or citation[8]), "draft": draft}


def _web_header(text, meta, title, author):
    """Match explicit web signatures, adoption notices and statistical bulletins."""
    site, og = _norm(meta.get("og:site_name", "")), _norm(meta.get("og:title", ""))
    pub = meta.get("article:published_time", "")
    site_author = False
    year = None
    page = _REFERENCE.split(text[:6000], 1)[0]
    # Some citation styles append the site and publication date to the title.
    # Only remove the suffix if each field is independently corroborated.
    dated = re.search(r"\.\s+([^.\n,]+),\s+(\d{1,2})\.\s+(\w+)\.?$", title)
    if dated and site and _norm(dated[1]) == site and dated[3].lower() in _MONTHS:
        main = title[:dated.start()]
        day = f"-{_MONTHS.index(dated[3].lower())+1:02d}-{int(dated[2]):02d}"
        if (pub[4:10] == day and og in (_norm(main), _norm(main)+" "+site)
                and _contains(_norm(main), _norm(page))):
            title = main
    expected = _norm(title)
    if expected and og and author:
        # A platform name alone is not authorship. Check genre, attribution
        # and a separate institutional signature, and reject personal bylines.
        lines = [_norm(s) for s in page.splitlines()]
        content = _norm(page).partition(og)[2]
        if site == author and og == expected and og in lines and pub:
            site_author = ("news release" in lines and _contains(author, content)
                           and not re.search(r"(?im)^\s*(?:by |written by |autor:)", page))
        if og == author+" "+expected and og in lines and author in lines:
            date = re.match(rf"\s*date (?:and place )?of adoption \d{{1,2}} (?:{_MONTH_RE}) (\d{{4}})\b",
                            content, re.I)
            if date:
                year, site_author = date[1], True
    if re.search(r"\bISSN\s+\d{4}-\d{3}[\dX]\b", page[:250]):
        imprint = _norm(text[-2000:])
        if _contains("objavljuje "+author, imprint) and _contains(expected, _norm(page[:700])):
            date = re.search(r"\b\d{1,2}\.\s+(\w+)\s+(\d{4})\b", page[:150])
            if date and date[1].lower() in _MONTHS:
                year, site_author = date[2], True
    return title, site_author, year


def _printed_years(front, first_page, title):
    """Require a date label, imprint, dateline or journal issue layout."""
    years = set()
    for book_year, correction in re.findall(
            r"(?im)^\s*© [^\n]{4,150}?\b(\d{4})(?:, corrected publication (\d{4}))?\. "
            r"This book is (?:published|an open)", front):
        years.add(book_year)
        if correction:
            years.add(correction)
    for line in front.splitlines():
        line = line.strip()
        if not line or len(line) > 180 or _norm(line) == title:
            continue
        # Submission and acceptance may share a line with first publication.
        publication = re.search(r"(?i)\b(?:first )?published (?:online|on)\s*:?\s*\d", line)
        if publication:
            line = line[publication.start():]
        if (re.search(r"(?i)\b(?:first published(?: online)?|online published|published(?: online| on)?"
                      r"|publication date|godina (?:izdanja|objave)|objavljeno|datum objave|year)"
                      r"\s*[:.]?\s*(?=\d)", line)
                or re.fullmatch(r"(?:[\w -]+,\s*)?\d{4}\.?", line)
                or re.fullmatch(r"\d{4}\s+[A-Z][a-z]{2}\s+\d{1,2}\s+[A-Z][a-z]", line)
                or re.search(r"\bVol\.\s*\d+\s*\(\d{4}\)", line, re.I)):
            years.update(_YEAR.findall(_DOI.sub("", line)))
    # Covers often combine issue dates and historical dates in other lines.
    for pattern in (
            r"(?m)^[^\n]{0,80}?\b((?:19|20)\d{2})\s+\d+\s*\(\d+\)\s+\d+[–-]\d+\s*$",
            r"(?m)^\s*\((\d{4})\)\s+\d+\s*\(\d+\)\s+e\d+\s*[–-]\s*\d+/\d+\s*$",
            r"(?m)^\s*n[º°]\s+\d+\s+\w{3}\./\w{3}\.\s+(\d{4})\s*$"):
        years.update(re.findall(pattern, first_page))
    return years


def _without_cover_title(front, expected):
    """Remove a standalone title, including wrapped lines, before checking signatures."""
    lines = front.splitlines()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        for j in range(i+1, min(i+9, len(lines)+1)):
            candidate = _norm(re.sub(r"(?i)^\s*(?:title|naslov):\s*", "", " ".join(lines[i:j])))
            if candidate == expected:
                return "\n".join(lines[:i] + lines[j:])
            if not expected.startswith(candidate):
                break
    return front


def _signed_names(front, groups, title):
    """Use author lines rather than mentions in abstracts, titles or prose."""
    signatures = set()
    for line in front.splitlines():
        line = line.strip()
        if not line or len(line) > 250 or _norm(line) == title:
            continue
        line = re.sub(r"(?i)^(?:authors?(?:\(s\))?|autori?|by|written by|izradili)\s*:?\s+", "", line)
        line = re.sub(r"(?i)(?:\s*\([^()]+\))?,\s*published on\s+.*$", "", line)
        line = re.sub(r"(?<=[^\W\d_])\d{1,2}(?:,\d{1,2})*$", "", line)
        normalized = _norm(line)
        # Multiple byline contributors may share one line. Require every
        # remaining token to belong to a reported name or a conjunction.
        remainder = " "+normalized+" "
        found = set()
        for i, group in enumerate(groups):
            for form in group:
                if form and " "+form+" " in remainder:
                    remainder = remainder.replace(" "+form+" ", " ")
                    found.add(i)
                    break
        if not set(remainder.split()) - {"and", "i"}:
            signatures.update(found)
    return signatures


def _names(value):
    return ";".join(_norm(" ".join(reversed(x.split(",")))) for x in
                    re.split(r"\s*;\s*|\s+i\s+(?=[^,;]+,)", value))


def _acronym(s):
    return "".join(w[0] for w in s.split() if w[0].isupper() and w not in {"ZA", "I", "U", "NA", "OD"})


def _archive_revision(text, meta, page, title, author, year, venue):
    """Distinguish first publication, substantive revision and archive edition."""
    edition = re.match(r"([^\n]+) Archive\n(Spring|Summer|Fall|Winter) (\d{4}) Edition\n", text)
    date = re.search(r"\n([^\n]+)\nFirst published \w+ \w+ \d+, (\d{4})"
                     r"(?:; substantive revision \w+ \w+ \d+, (\d{4}))?\s*\n", text[:1800])
    entry = meta["citation_title"]
    if not edition or not date or date[1] != entry or date[2] != meta.get("citation_publication_date", "")[:4]:
        return False
    label, season, volume = edition.groups()
    if ((date[3] or date[2]) != year or year > volume or page != f"{entry} ({label}/{season} {volume} Edition)"
            or _names(meta.get("citation_author", "")) != _names(author)
            or meta.get("dc.title", entry) != entry or _names(meta.get("dc.creator", author)) != _names(author)):
        return False
    term = {"Spring": "proljeća", "Summer": "ljeta", "Fall": "jeseni", "Winter": "zime"}[season]
    for kind in ("mrežna", "arhivska"):
        suffix = _norm(f"{label} {kind} inačica iz {term} {volume}")
        if title == _norm(entry)+" "+suffix or (title == _norm(entry) and _norm(venue) == suffix):
            return True
    return False


def _diplomatic_record(text, url, meta, title, author, year):
    """Bind the series, volume, document number, heading, signature and date."""
    if urlsplit(url).hostname != "history.state.gov":
        return False
    m = re.search(r"\nDocument (\d+)\nForeign Relations of the United States, (\d{4})–(\d{4}), "
                  r"Volume ([IVXLCDM]+),[^\n]+\n\[Page \d+\]\n\1\. ([\s\S]{1,320}?) 1\n"
                  r"[^,\n]+, (\w+) (\d+), (\d{4}) \.\n", text[:9000])
    if not m or year != m[8] or not m[2] <= year <= m[3] or not url.endswith("/d"+m[1]):
        return False
    suffix = f" frus {m[2]} {m[3]} sv {m[4].lower()} dokument {m[1]}"
    heading = " ".join(m[5].split())
    if not title.endswith(suffix) or heading != meta.get("og:title"):
        return False
    main = title[:-len(suffix)]
    if heading.startswith("Report Prepared by the "):
        report = re.match(r"\[[^\]]+\]\n([^\n]+(?:\n[^\n]+)?)\nConclusions\n", text[m.end():m.end()+500])
        committee = heading.removeprefix("Report Prepared by the ").split(",")[0]
        return bool(report and _norm(report[1]) == main and
                    _norm(re.sub(r" in the \d{4}s$", "", committee)) == _norm(author))
    letter = re.fullmatch(r"Letter From (.+?) \(([^()]+)\) to (.+)", heading)
    signed = re.search(r"\n(?:Sincerely|Respectfully yours),\n([^\n]+)\nSource:", text)
    family, _, given = author.partition(", ")
    if (not letter or not signed or not given or family != letter[2] or m[6] not in _EN_MONTHS
            or author not in text.rsplit("\nPersons\n", 1)[-1].splitlines()):
        return False
    initials = " ".join(w[0] for w in given.split())+" "+family
    if _norm(signed[1]) not in (_names(author), _norm(initials)):
        return False
    sender = re.sub(r"the ((?:[A-Z]\w+ |and ){2,}[A-Z]\w+)$", lambda a: _acronym(a[1]), letter[1])
    end = _norm(f"to {letter[3]} {m[7]} {_MONTHS[_EN_MONTHS.index(m[6])]}")
    return main in ("letter "+end, _norm("Letter from "+sender)+" "+end)


def _transcript(head, page, title, person, year):
    m = re.search(r"\n(\d{4}) (\w{3}) (\d+) (\w{2})\n([^\n]+)\n([^\n]+)\nDocument type:\n", head)
    if not m or year != m[1] or person != _norm(m[5]) or not page.startswith(_norm(m[6])+" "):
        return False
    try:
        index = [x[:3] for x in _EN_MONTHS].index(m[2])
        date = datetime(int(year), index+1, int(m[3]))
    except ValueError:
        return False
    if m[4] != "Mo Tu We Th Fr Sa Su".split()[date.weekday()]:
        return False
    dated = f" {date.day} {_MONTHS[index]}"
    main = _norm(re.sub(r"\s*\([^()]+\)$", "", m[6].split(": ")[-1]))
    venue = re.search(r"\nVenue:\n([^\n]+)", head)
    if venue and title == main+" "+_norm(venue[1].split(", ")[-1])+dated:
        return True
    if title == main+dated and main in map(_norm, head.splitlines()) and "Listed by date of publication." in head:
        return True
    interview = re.search(r"\nSource:\n[^\n]+, (\d+) (\w+) (\d{4})\nJournalist:\n([^,\n]+),", head)
    if interview and interview[3] == year and interview[2] in _EN_MONTHS:
        by = " ".join(w+"om" for w in _norm(interview[4]).split())
        published = _MONTHS[_EN_MONTHS.index(interview[2])]
        return title == f"{main} razgovor s {by}{dated} objavljen {interview[1]} {published}"
    return False


def _studio_catalogue(text, url, heading, title, author, year):
    """Match studio, release year and the director in both heading and credits."""
    film = re.search(r"\n([^\n]+)\nРежиссёры: ([А-Яа-яЁё]+) ([А-Яа-яЁё]+)\n[\s\S]*?"
                     r"\nДата выхода: (\d{4})\nДлительность: \d+ мин\nРежиссёры: \2 \3\n", text[:3200])
    studio = re.search(r"Киноконцерн «([А-Яа-яЁё]+)» © \d{4} Все права защищены", text[-1400:])
    if not film or not studio or heading != film[1] or year != film[4]:
        return False
    letters = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                       "a b v g d e jo ž z i j k l m n o p r s t u f h c č š šč _ i _ e ju ja".split()))

    def transliterate(s):
        return "".join(letters[c] for c in re.sub("ий$", "и", s.lower())).replace("_", "")

    name = transliterate(studio[1])
    return (name == author.lower() and urlsplit(url).hostname.removeprefix("www.") == name+".ru"
            and title == _norm(f"{film[1]} Filmski katalog, redatelj {transliterate(film[3])} {transliterate(film[2])}"))


def _archival_web(text, url, meta, heading, title, author, year, venue):
    head, footer = text[:6000], text[-2400:]
    page, person = _norm(heading), _names(author)
    site, social = _norm(meta.get("og:site_name", "")), _norm(meta.get("og:title", ""))
    if meta.get("og:url", url).replace("https://test.history.state.gov/", "https://history.state.gov/") != url:
        return False
    if any(k in meta for k in ("author", "article:author", "parsely-author")):
        return False
    if "citation_title" in meta:
        return _archive_revision(text, meta, heading, title, author, year, venue)
    if (any(k in meta for k in ("citation_author", "dc.creator", "dc.title", "citation_publication_date"))
            or re.search(r"\n(?:By |Written by |Autor:)", head.split("\nArchives\n")[-1], re.I)):
        return False
    if _studio_catalogue(text, url, heading, title, author, year):
        return True
    if _diplomatic_record(text, url, meta, title, author, year) or _transcript(head, page, title, person, year):
        return True
    quoted = re.search(r"\nSource\n([^:\n]+): “([^”]+)” \(([a-zA-Z]+) (\d{4})\)\n", head)
    if (quoted and quoted[3] in _EN_MONTHS and _norm(quoted[0].strip()[7:]) == social
            and page.startswith(social+" ") and _norm(quoted[1]) == person
            and _norm(quoted[2]) == title and quoted[4] == year):
        return True
    speech = re.search(r"\n([^\n]+)\n\d+(?:st|nd|rd|th) President of the [^\n]+\n([^\n]+)\n(\w+) (\d+), (\d{4})\n", head)
    if (speech and speech[5] == year and _norm(speech[1]) == person and speech[3] in _EN_MONTHS
            and page.startswith(_norm(speech[2])+" ")):
        day = _MONTHS[_EN_MONTHS.index(speech[3])]
        series = page[len(_norm(speech[2]))+1:]
        if (title == _norm(f"{speech[2]} {speech[4]} {day}")+" "+series
                and person+" "+_norm(speech[2])+" online by " in _norm(footer) and series in _norm(footer)):
            return True
    library = re.search(r"\nDate\n(\d\d)/(\d\d)/(\d{4})\n([^\n]+)\nPresidential Library", footer)
    if (library and year == library[3] and person == _norm(library[4]) and page == social+" "+person
            and social.endswith(" "+year) and list(map(_norm, head.splitlines())).count(social) >= 2
            and 1 <= int(library[1]) <= 12 and title == f"{social[:-5]} {int(library[2])} {_MONTHS[int(library[1])-1]}"):
        return True
    copyright = re.search(r"©\s*\d{4} ([^\n]+)", footer)
    if (copyright and _norm(copyright[1]) == _norm(author) and site.endswith(" "+_norm(author))
            and page == title+" "+year == social and url.endswith("/"+year)):
        award = re.search(r"\n([^\n]+)\n\| (\d{4})\n[^\n]+\n\w+day, (\w+) \d+, (\d{4})\n", head)
        if award and _norm(award[1]) == title and award[2] == year == award[4] and award[3] in _EN_MONTHS:
            return True
    if not site or site != _norm(author) or not meta.get("og:url"):
        return False
    lines = list(map(_norm, head.splitlines()))
    if page == social and page.endswith(" "+site) and site in lines and "OFFICIAL SELECTION" in head:
        film = page[:-len(site)-1]
        for i in range(2, len(lines)-1):
            if (lines[i] == year and film in (lines[i-2], " ".join(lines[max(i-3, 0):i-1]))
                    and lines[i-1] and lines[i+1] and title == film+" "+lines[i+1]):
                return True
    chapter = re.search(r"\n([^\n]+ (\d{4})): ([^\n]+)\nEvents of (\d{4})\n", head)
    return bool(chapter and copyright and _norm(copyright[1]) == site and year == chapter[2]
                and meta.get("article:published_time", "").startswith(year+"-") and "/"+year+"/country-chapters/" in url
                and social.endswith(_norm(chapter[1]+" "+chapter[3])) and page.endswith(site) and title == _norm(chapter[0]))


def _archival_pdf(text, meta, title, author, year):
    cover, _, article = text[:4200].partition("\f")
    if not article or meta.get("citation_title") or meta.get("citation_author"):
        return False
    lines = [x.strip() for x in re.split(r"\n\s*\n", cover) if x.strip()]
    if len(lines) >= 4:
        date = re.fullmatch(r"(siječanj|veljača|ožujak|travanj|svibanj|lipanj|srpanj|kolovoz|rujan|listopad|studeni|prosinac) (\d{4})\.", lines[3])
        if (date and date[2] == year and _norm(lines[1]) == _norm(author) and len(_acronym(lines[0])) >= 3
                and title == _norm(lines[2]+" "+_acronym(lines[0])) and title.startswith("izvještaj o radu ")):
            return True
    issue = re.match(r"\s*Vol\. \d+ \((\d{4})\) pp\. (\d+)-(\d+)\s+([^\f]{5,300}?)\nby ([^\n]+)", article)
    return bool(issue and issue[1] == year and _norm(issue[4]) == title and _norm(issue[5]) == _names(author)
                and "This is the published version" in cover and "Citation:" in cover
                and year+" "+title+" " in _norm(cover) and f" pp {issue[2]} {issue[3]} " in _norm(cover))


def _corroborated_edition(doc, title, author, year):
    """Date a corrected preprint or revised collection item using an independent snapshot."""
    cat = doc["metadata"].get("catalog")
    if not isinstance(cat, dict) or not doc.get("textSha256"):
        return False
    url, text = _string(cat.get("url")), cat.get("text")
    if (not url.startswith("https://") or url == doc["url"] or not isinstance(text, str)
            or hashlib.sha256(text.encode()).hexdigest() != cat.get("textSha256")):
        return False
    corrected = re.fullmatch(r"(.+?)\. U (.+?) \(ur\.\), (.+?)\. Ispravljeni predtisak", title, re.I)
    if corrected and url.startswith("https://api.crossref.org/works/"):
        cover = re.match(r"\s*([^\n]+)\s+([^\n]+)\s+([^\n]+) ed\. ([^(\n]+) \(([^,\n]+), forthcoming,"
                         r"\s*(\d{4})\)\.\s+Corrected pre-print\.\s*\n", doc["text"][:900], re.I)
        if (not cover or len(cover[5]) < 3 or cover[6] != year or _norm(cover[1]) != _norm(corrected[1])
                or _norm(cover[2]) != _names(author) or _norm(cover[3]) != _norm(corrected[3])):
            return False
        editor = _norm(cover[4]).split()
        if not editor or " ".join([w[0] for w in editor[:-1]] + editor[-1:]) != _norm(corrected[2]):
            return False
        try:
            response = json.loads(text)
            m = response["message"]
            return bool(response["status"] == "ok" and m["type"] == "book-chapter"
                        and url == "https://api.crossref.org/works/"+m["DOI"] and _DOI.fullmatch(m["DOI"])
                        and not m.get("update-to") and not m.get("relation", {}).get("is-retracted-by")
                        and len(m["title"]) == 1 and _norm(m["title"][0]) == _norm(cover[1])
                        and _norm(m["container-title"][0]) == _norm(cover[3])
                        and _norm(m["publisher"]).startswith(_norm(cover[5]))
                        and str(m["published"]["date-parts"][0][0]) == year
                        and str(m["published-print"]["date-parts"][0][0]) == year
                        and len(m["author"]) == 1
                        and _names(author) == _norm(m["author"][0]["given"]+" "+m["author"][0]["family"]))
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            return False
    if (urlsplit(doc["url"]).hostname != "archive.org" or _names(author) != _norm(_string(doc["metadata"].get("author")))
            or not re.fullmatch(r"https://[^/]+\.fi/bitstreams/[\da-f-]+/download", url)):
        return False
    chapter, book = _norm(title), _norm(doc["text"])
    start = book.find(chapter+" vorbemerkung ")
    if start < 0:
        return False
    revision = re.search(r"umgestaltung und erweiterung von artikeln welche im \w+ (\d{4}) ", book[start:start+350])
    if not revision or revision[1] >= year or chapter+" sommer "+revision[1] not in book[-32000:]:
        return False
    paper = " ".join(text.split())
    publication = re.search(r"([^.]{1,140}) revised the articles in \w+ (\d{4}) into a book, "
                            r"published in (\w+) (\d{4}) as ([^(]+) \(", paper)
    return bool(publication and publication[2] == revision[1] and publication[4] == year
                and publication[3] in _EN_MONTHS and _norm(publication[5]) == chapter
                and _norm(publication[1]).split(" ")[-1] == _names(author).split(" ")[-1]
                and _names(author)+" wrote " in _norm(paper[max(0, publication.start()-200):publication.start()]))


def check_identity(source, document):
    """Return verified only for a complete, corroborated bibliographic identity."""
    if not isinstance(source, dict) or not isinstance(document, dict) or not document:
        return {"status": "needs_review", "reasons": ["Nedostaje izvor ili snimka dokumenta."]}
    review, conflicts = [], []
    raw = document.get("metadata") or {}
    meta = {str(k).lower(): "; ".join(map(str, v)) if isinstance(v, list) else str(v)
            for k, v in raw.items() if v} if isinstance(raw, dict) else {}
    url = _string(document.get("url"))
    digest = _string(document.get("sha256"))
    ref = _string(source.get("urlOrDoi"))
    if not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
        review.append("Nedostaje valjan SHA-256 snimke.")
    text = _string(document.get("text"))
    if "textSha256" in document and hashlib.sha256(
            (document["text"] if text else "").encode()).hexdigest() != document["textSha256"]:
        conflicts.append("Kontrolni sažetak teksta se ne podudara.")
    if "checkedAt" in document:
        try:
            if datetime.fromisoformat(_string(document["checkedAt"])).tzinfo is None:
                raise ValueError
        except ValueError:
            review.append("Nevaljano vrijeme dohvata snimke.")
    front = _END.split(text[:3000], 1)[0]
    # Only explicit journal issue lines may corroborate dates after the abstract.
    first_page = _REFERENCE.split(text[:6000].split("\f", 1)[0], 1)[0]
    heading = _string(document.get("title"))
    if re.search(r"(?i)\b(?:captcha|access denied|page not found|pristup odbijen)\b",
                 heading + " " + front[:150]):
        review.append("Snimka možda prikazuje obavijest o nedostupnosti dokumenta.")
    if not front.strip():
        review.append("Nedostaje početak teksta dokumenta.")
    doi = _doi(ref)
    if source.get("doi"):
        direct = _doi(_string(source["doi"]))
        if not _DOI.fullmatch(direct) or (_DOI.fullmatch(doi) and direct != doi):
            conflicts.append("DOI u navodu razlikuje se od adrese.")
        elif _is_url(ref) or direct == doi:
            doi = direct
    if not _is_url(url) or not ref:
        review.append("Nedostaje adresa snimke ili izvora.")
    elif _DOI.fullmatch(doi):
        tagged = {_doi(meta[k]) for k in ("citation_doi", "prism.doi", "doi") if k in meta}
        printed = {d.lower().rstrip(".,;") for d in _DOI.findall(front)}
        if _DOI.fullmatch(_doi(url)) and _doi(url) != doi:
            conflicts.append("DOI odredišta ne odgovara izvoru.")
        if tagged and tagged != {doi}:
            conflicts.append("DOI u metapodatcima ne odgovara izvoru.")
        elif doi not in tagged and doi not in printed:
            review.append("DOI nije potvrđen u zaglavlju ili metapodatcima.")
        elif printed - {doi}:
            review.append("Zaglavlje sadrži više mogućih DOI oznaka.")
    elif ref != url:
        conflicts.append("Adresa snimke ne odgovara citiranoj adresi.")

    title = _string(source.get("title"))
    author = _string(source.get("authors"))
    year = re.fullmatch(r"((?:1[5-9]|20)\d\d)[a-z]?", str(source.get("year", "")))
    if (not review and not conflicts and year and author and _norm(title) and not _ISSUE.search(title)
            and not _DOI.fullmatch(doi) and not source.get("doi") and not source.get("edition")
            and not source.get("version") and not source.get("editionAmbiguous") and not document.get("editionAmbiguous")
            and not any(k in meta for k in ("citation_doi", "prism.doi", "doi"))
            and not re.search(r"\b(?:retracted|withdrawn|revised edition|accepted (?:manuscript|version))\b", front, re.I)):
        if (document.get("kind") == "PDF" and isinstance(document.get("metadata"), dict)
                and not any(k in meta for k in ("citation_author", "citation_title", "citation_publication_date"))
                and _corroborated_edition(document, title, author, year[1])):
            return {"status": "verified", "reasons": [], "url": url, "sha256": digest}
        if re.search(r"\bpre[- ]?print\b", front, re.I):
            return {"status": "needs_review", "reasons": ["Nejednoznačno izdanje."], "url": url, "sha256": digest}
        resolved = isinstance(document.get("metadata"), dict) and scholarly_edition(source, document)
        if not resolved and document.get("kind") == "PDF" and urlsplit(url).hostname == "urn.nsk.hr" and re.search(
                r"Trajna poveznica|Permanent link", front, re.I):
            return {"status": "needs_review", "reasons": ["Provjeriti naslov i autora unutar repozitorijskog PDF-a."],
                    "url": url, "sha256": digest}
        if not resolved and not any(k in meta for k in ("citation_date", "year", "dc.date.issued", "publication_date",
                                                        "published", "edition", "version")):
            if document.get("kind") == "HTML":
                resolved = _archival_web(text, url, meta, heading, _norm(title), author, year[1],
                                         _string(source.get("venue")))
            elif document.get("kind") == "PDF" and not any(
                    k in meta for k in ("citation_publication_date", "dc.creator", "dc.title")):
                resolved = _archival_pdf(text, meta, _norm(title), author, year[1])
        if resolved:
            return {"status": "verified", "reasons": [], "url": url, "sha256": digest}
    minutes = _minutes(title, _string(source.get("authors")), front)
    if minutes and minutes.get("error"):
        (conflicts if minutes.get("conflict") else review).append(minutes["error"])
    meeting = bool(minutes and minutes.get("date"))
    if meeting and minutes["editionAmbiguous"]:
        review.append("Provjeriti oznaku prijedloga ili nacrta zapisnika u navodu.")
    site_author, webpage_year = False, None
    if document.get("kind") == "HTML" or "og:title" in meta:
        title, site_author, webpage_year = _web_header(
            text, meta, title, _norm(_string(source.get("authors"))))
    issue = _ISSUE.search(title)
    official = None
    if issue:
        official = _ISSUE.search(front[:600])
        if not official:
            review.append("Nedostaje oznaka izdanja Narodnih novina.")
        elif issue[1] != official[1] or issue[2][-2:] != official[2][-2:]:
            conflicts.append("Broj ili godište Narodnih novina ne odgovara navodu.")
        elif not re.match(r"\s*\(\d{1,2}\.\s*\d{1,2}\.\s*"+official[2]+r"\.\)", front[official.end():]):
            review.append("Provjeriti datum izdanja Narodnih novina.")
        title = _ISSUE.sub("", title)
    expected = _norm(title)
    without_title = _without_cover_title(front, expected)
    if not meeting and not heading and not issue and not meta.get("citation_title") and without_title == front:
        review.append("Izostaje zasebna potvrda naslova dokumenta.")
    if not expected or not meeting and not any(_contains(expected, _norm(t)) for t in
                               (heading, front, meta.get("citation_title", ""), meta.get("title", ""))):
        review.append("Naslov nije potvrđen u zaglavlju dokumenta.")
    tagged_title = _norm(meta.get("citation_title", ""))
    if tagged_title and expected and tagged_title != expected and not _contains(tagged_title, expected):
        conflicts.append("Bibliografski naslov dokumenta razlikuje se od navedenog.")
    # PDF generators commonly write the source filename as the title.
    technical_title = bool(document.get("kind") == "PDF" and re.fullmatch(
        r"(?:[^/\\\n]{1,130}\.(?:indd|qxd)|ISO \d+ - .*\(PDF/X\)|Microsoft (?:Word|PowerPoint) - .+|[A-Za-z0-9_-]*\d[A-Za-z0-9_-]*(?: \d+\.\.\d+)?)", heading, re.I))
    if (heading and expected and not technical_title and not _contains(expected, _norm(heading))
            and not _contains(_norm(heading), expected) and not issue):
        review.append("Zaseban naslov snimke traži provjeru.")
    if (document.get("editionAmbiguous") or source.get("editionAmbiguous")
            or re.search(r"\b(?:pre[- ]?print|accepted (?:manuscript|version)|"
                         r"post[- ]?print|revised edition)\b", front[:1000], re.I)):
        review.append("Nejednoznačno izdanje.")
    cited = _versions(title)
    printed_versions = _versions(heading + "\n" + front[:1000])
    for key in ("edition", "version"):
        value, observed = str(source.get(key) or ""), meta.get(key, "")
        if value and observed and _norm(value) != _norm(observed):
            conflicts.append("Izdanje se razlikuje od citiranog.")
        if value and not observed and value not in printed_versions:
            review.append("Nedostaje potvrda citiranog izdanja.")
        if value:
            cited.update(_versions(f"{key} {value}"))
        if observed:
            printed_versions.update(_versions(f"{key} {observed}"))
    if printed_versions and cited != printed_versions:
        (conflicts if cited else review).append("Različita ili nepotpuna oznaka izdanja.")
    if re.search(r"\b(?:retracted|withdrawn|povučen[ao]?)\b", heading + " " + front[:300], re.I):
        review.append("Moguća povučena publikacija.")

    # Do not let a title prove its own authorship or date (e.g. annual reports).
    author_groups = _authors(source.get("authors"))
    signature_text = without_title
    if document.get("kind") == "PDF" and re.fullmatch(r"https://hrcak\.srce\.hr/file/[1-9]\d*",url):
        signature_text = re.sub(r"(?im)^[ \t]*Dr\.\s*sc\.\s+([^,\n]+),\s*(?:redoviti|izvanredni)\s+profesor\b[^\n]*",r"\1",without_title)
    signatures = _signed_names(signature_text, author_groups, expected)
    if technical_title and without_title == front:
        review.append("Tehnički naslov PDF-a traži zasebnu potvrdu na naslovnici.")
    byline = meta.get("citation_author") or meta.get("dc.creator")
    names = _norm(byline or ("" if document.get("kind") == "PDF" else meta.get("author", "")))
    if not byline and meta.get("article:author"):
        names = _norm(meta["article:author"])
        site_author = False
        if any(not any(_contains(f, names) for f in group) for group in author_groups):
            review.append("Potpis članka razlikuje se od navoda.")
    if meeting and not minutes["author"]:
        review.append("Autor ne odgovara senatu iz zaglavlja zapisnika.")
    if not meeting and not site_author and (not author_groups or any(
            i not in signatures and not any(_contains(f, names) for f in group)
            for i, group in enumerate(author_groups))):
        review.append("Nisu potvrđeni svi navedeni autori.")
    if byline and len(byline.split(";")) > len(author_groups):
        review.append("Bibliografski zapis navodi dodatne autore.")
    if byline and any(not any(_contains(f, names) for f in group) for group in author_groups):
        conflicts.append("Bibliografsko autorstvo ne odgovara navodu.")

    y = re.fullmatch(r"((?:1[5-9]|20)\d\d)[a-z]?", str(source.get("year", "")))
    published = set()
    for key in ("citation_publication_date", "citation_date", "citation_online_date", "article:published_time",
                "dc.date.issued", "publication_date", "published", "year"):
        published.update(_YEAR.findall(meta.get(key, "")))
    years = _printed_years(without_title, first_page, expected)
    if re.fullmatch(r"https://hrcak\.srce\.hr/file/[1-9]\d*", url) and document.get("kind")=="PDF":
        # Explicit issue mastheads or footers on the first page only.
        mastheads = (
            r"^godina\s+\d+,\s*[^\d,]{3,15}\s+((?:19|20)\d{2}),\s*broj\s+\d+:\s*\d+[-–]\d+$",
            r"^[^\d\n]{3,70}\s+\(\d{4}\)\s+v\.\s*\d+,\s*br\.\s*\d+,\s*\d+[-–]\d+\s+\(((?:19|20)\d{2})\)(?:\s+\d+)?$",
            r"^[^\d\n]{3,76},\s*god\.\s*\d+,\s*br\.\s*\d+(?:[-–]\d+)?,\s*((?:19|20)\d{2}),\s*str\.\s*\d+[-–]\d+(?:\s+\d+)?$",
            r"^[^\d\n]{3,76},\s*Vol\.\s*(?:\d+|[IVXLCDM]+),\s*\(((?:19|20)\d{2})\.?\),\s*br\.\s*\d+(?:[-–]\d+)?,\s*str\.\s*\d+[-–]\d+(?:\s+\d+)?$",
            r"^broj\s+\d+\s*[-–]\s*(?:siječanj|veljača|ožujak|travanj|svibanj|lipanj|srpanj|kolovoz|rujan|listopad|studeni|prosinac)\s+((?:19|20)\d{2})\.\s+\d+$",
            r",\s*Anali\s+\d+\s*\(\d+\)\s+\d+[-–]\d+\s+\(((?:19|20)\d{2})\)$",
        )
        for line in first_page[:4200].splitlines():
            for pattern in mastheads:
                if printed := re.search(pattern,line.strip(),re.I):
                    years.add(printed[1])
    if meeting:
        years.add(minutes["date"][:4])
    if webpage_year:
        years.add(webpage_year)
    if not y:
        review.append("Nedostaje godina objave izvora.")
    elif published and y[1] not in published and (
            y[1] in years or y[1] in _YEAR.findall(heading) or printed_versions):
        review.append("Moguća razlika datuma tiska i mrežnog izdanja.")
    elif published and y[1] not in published:
        conflicts.append("Godina objave u metapodatcima ne odgovara navodu.")
    elif len(published) > 1:
        review.append("Metapodatci upućuju na više godina izdanja.")
    elif issue and (not y[1].endswith(issue[2])
                    or (official and not y[1].endswith(official[2]))):
        conflicts.append("Godina i godište Narodnih novina ne podudaraju se.")
    elif published and not issue and years and years != {y[1]}:
        review.append("Provjeriti različite godine u tekstu i metapodatcima.")
    elif not published and not issue and years != {y[1]}:
        review.append("Godina objave nije jednoznačno potvrđena u zaglavlju.")
    return {"status": "conflict" if conflicts else "needs_review" if review else "verified",
            "reasons": conflicts + review, "url": url, "sha256": digest,
            **({"minutes": minutes} if minutes else {})}
