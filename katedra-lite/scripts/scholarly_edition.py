"""Edition-specific evidence for legal instruments, collected writings and critical editions."""

import hashlib
from catalog_identity import catalog_identity
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

RULES = json.loads(
    Path(__file__).with_name("edition_rules.json").read_text(encoding="utf8")
)


def norm(s):
    s = unicodedata.normalize("NFKD", s).lower()
    return re.sub(
        r"[\W_]+", " ", "".join(c for c in s if not unicodedata.combining(c))
    ).strip()


def scholarly_edition(source, doc):
    url = urlsplit(doc["url"])
    if url.scheme != "https" or url.username or url.password:
        return False
    author = norm(source["authors"])
    title = norm(source["title"])
    year = re.sub("[a-z]$", "", str(source["year"]))
    if not re.fullmatch("[0-9]{4}", year) or not title or not doc.get("textSha256"):
        return False
    host = url.hostname
    if host == "urn.nsk.hr" and doc.get("kind") == "PDF":
        cover = " ".join(doc["text"].split("\f", 1)[0].split())
        heading = re.match(
            r"^(.{3,600}?) Master's thesis / Diplomski rad(?: \(sveučilišni\))? (\d{4}) Degree Grantor ",
            cover,
            re.I,
        )
        urn = re.search(
            r"Permanent link / Trajna poveznica: (https://urn\.nsk\.hr/urn:nbn:hr:\d+:\d+)(?: |$)",
            cover,
        )
        if (
            not heading
            or not urn
            or urn[1] != doc["url"]
            or heading[2] != year
            or "," not in heading[1]
        ):
            return False
        inside = norm(" ".join(doc["text"].split("\f")[1:4])[:6000])
        if title.replace(" ", "") not in inside.replace(" ", "") or not set(author.split()) <= set(inside.split()):
            return False
        head = norm(heading[1])
        name = head[len(title) + 1 :]
        byline = norm(heading[1].rsplit(",", 1)[1])
        return bool(
            byline
            and head.startswith(title + " ")
            and name.endswith(" " + byline)
            and author in (name, byline + " " + name[: -len(byline) - 1])
        )
    if host == "archive.org":
        by = doc["metadata"].get("author")
        if (
            not isinstance(by, str)
            or not by
            or ", " not in source["authors"]
            or norm(" ".join(reversed(source["authors"].split(", ")))) != norm(by)
        ):
            return False
        raw = " ".join(doc["text"].split())
        start = raw.find(source["title"] + " Vorbemerkung")
        if (
            start >= 0
            and "umgestaltung und erweiterung von artikeln"
            in raw[start : start + 450].lower()
        ):
            return False
        toc = norm(raw[-32000:])
        item = re.search(
            r"(?:^| )" + re.escape(title) + r" [a-z]+ " + year + r" (\d{1,4}) ", toc
        )
        if item and title + " " in norm(raw[: max(0, len(raw) - 32000)]):
            return True
        # A dated author's foreword can resolve an OCR error in the contents.
        return start >= 0 and bool(
            re.search(
                r"\d{1,2}\. [A-Za-z]+ " + year + " " + re.escape(by) + r"\b",
                raw[start : start + 1600],
            )
        )
    if host == "mwg-digital.badw.de":
        raw = " ".join(doc["text"].split())
        if "Die digitale Max Weber-Gesamtausgabe" not in raw:
            return False
        if author == "weber max":
            lecture = re.search(
                r"2\. Text (.{5,80}?) (\d{4}) in: MWG I/\d+, hg\. von", raw
            )
            if lecture and year == lecture[2]:
                name = norm(lecture[1])
                if url.path.endswith("/stichwortmanuskript/"):
                    return (
                        title == "stichwortmanuskript zu " + name
                        and "[1. Stichwortmanuskript zu „" + lecture[1] + "“] N1" in raw
                    )
                if title == name and url.path == "/" + name.replace(" ", "-") + "/":
                    return bool(
                        re.search(
                            r"\[\d+\] \[B \d+\] " + re.escape(lecture[1]) + " ", raw
                        )
                    )
        cat = doc["metadata"].get("catalog")
        if (
            not isinstance(cat, dict)
            or not isinstance(cat.get("text"), str)
            or hashlib.sha256(cat["text"].encode()).hexdigest() != cat.get("textSha256")
        ):
            return False
        volume = re.search(
            r"MWG I/(\d+(?:-\d+)?): (.{5,160}?), hg\. von (.{4,160}?) \((\d{4})\)",
            cat["text"],
        )
        if (
            not volume
            or volume[4] != year
            or cat.get("url") != "https://mwg-digital.badw.de/band-i-" + volume[1] + "/"
        ):
            return False
        credit = "MWG I/" + volume[1] + ", hg. von " + volume[3]
        if credit not in raw:
            return False
        if author == "weber max":
            return (
                title == norm(volume[2]) and title + " " + norm(credit) in norm(raw)
            ) or (
                "[%s.]in: %s" % (source["title"], credit) in raw
                and " " + title + " editorischer bericht s "
                in " " + norm(cat["text"]) + " "
            )
        editors = " und ".join(
            " ".join(reversed(a.split(", "))) for a in source["authors"].split(" i ")
        )
        parent = re.search(r"2\. Text (.{5,80}?) \d{4} in: " + re.escape(credit), raw)
        return bool(
            parent
            and volume[3].split(" in Zusammenarbeit")[0] == editors
            and title == "editorischer bericht zu " + norm(parent[1])
            and url.path.endswith("/editorischer-bericht/")
            and re.search(r"\[\d+\] Editorischer Bericht Zur Entstehung", raw)
        )
    for rule in RULES:
        if host != rule["host"] or author != rule["author"]:
            continue
        t = " " + norm(doc["text"]) + " "
        m = re.search(rule["pattern"], t)
        heading = re.fullmatch(
            rule.get("heading", "(.*)"), norm(doc.get("title") or "")
        )
        if not m or not heading:
            continue

        def expand(s):
            return re.sub(r"\$(\d)", lambda x: m[int(x[1])], s).replace(
                "{heading}", heading[1]
            )

        if (
            expand(rule["title"]) == title
            and expand(rule["year"]) == year
            and ("path" not in rule or url.path == expand(rule["path"]))
            and all(" " + expand(term) + " " in t for term in rule["requires"])
        ):
            return True
    return catalog_identity(source, doc)
