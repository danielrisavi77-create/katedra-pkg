"""Conservative local checks for explicit measurements. Not proof of support."""
import re
import unicodedata

NUMERIC_REASONS = ("unit_context_not_found", "comparison_direction_mismatch",
                   "year_context_not_found", "baseline_context_not_found")
UNITS = (
    ("pp", r"postotn[a-z]* bod[a-z]*|percentage points?|p\.?\s*p\.?"),
    ("pct", r"%|posto|postot(?:ak|ka|aka)|per ?cent"),
    ("permille", r"‰|promil[a-z]*|per mille"),
    ("eur", r"€|eur(?:a|o|os)?"), ("usd", r"\$|usd|dolara?|dollars?"),
    ("hrk", r"hrk|kun[aeu]"), ("kg", r"kg|kilogram[a-z]*"),
    ("g", r"g(?!\.)|gram[a-z]*"), ("km", r"km|kilomet[a-z]*"),
    ("m", r"m|metara|metra|meters?"), ("people", r"osob[aeu]|ljudi|people|persons?"),
    ("votes", r"glas(?:a|ova)?|votes?"), ("seats", r"mandat[a-z]*|seats?"),
    ("children", r"djece|djevojčica i dječaka|djecom|children"),
    ("residents", r"stanovnik[a-z]*|residents?|inhabitants?"),
    ("time_h", r"sati|sata|hours?"), ("time_d", r"dana|days?"),
    ("area", r"km2|square kilome(?:tres|ters)"),
    ("respondents", r"ispitanik[a-z]*|respondents?"),
)
SCALES = (("k", r"tisu[ćc][aeu]|thousand"), ("M", r"milijun[a-z]*|million[s]?"),
          ("B", r"milijard[a-z]*|billion[s]?"))
DIRECTIONS = (
    ("up", r"rast|rasl[aoi]|poras[a-z]*|naras[a-z]*|poveć[a-z]*|porast[a-z]*|grew|rose|risen|increas[a-z]*|growth"),
    ("down", r"pad(?:a|u|om|ala|ao|ali)?|pao|pal[aoi]|smanj[a-z]*|sniž[a-z]*|opao|opal[aoi]|declin[a-z]*|decreas[a-z]*|fell|dropped|fall"),
    ("ge", r"najmanje|barem|at least|no less than"),
    ("le", r"najviše|at most|no more than"),
    ("gt", r"više od|već[aie] od|(?<!no )more than|above|over|greater than"),
    ("lt", r"manje od|manj[aie] od|(?<!no )less than|below|under|fewer than"),
)
NUM = r"[+−-]?\d+(?: \d{3}(?!\d))*(?:[.,]\d+)?"
BOUNDARY = r"[;!?]|(?<!\d)\.(?=\s)|\s(?:dok|whereas|while|ali|but)\s|\n"
BASE = r"(?:^| )(?:s|sa|od|from)\s+(" + NUM + r")\s*([^\d,;]{0,28}?)\s*(?:na|do|to)\s*$"
YEAR = r"(?<!\d)(?:18|19|20)\d\d(?!\d)"
RELATIVE = r"(?:u odnosu na|u usporedbi s[a]?|compared (?:to|with)|relative to|nego|than)\s+(" + YEAR + r")"


def _canonical(raw):
    # A single separator before three digits can denote a thousands group.
    if re.fullmatch(r"[+−-]?[1-9]\d{0,2}[.,]\d{3}", raw):
        return raw.replace(",", ".").replace("−", "-").lstrip("+")
    return re.sub(r"(\.\d*?)0+$", r"\1", raw.replace(" ", "").replace(",", ".")
                  .replace("−", "-").lstrip("+")).rstrip(".")


def _unit(before, after):
    rest = after.lstrip()
    scale = ""
    for key, pattern in SCALES:
        match = re.match("(?:" + pattern + r")(?![a-zčćžšđ0-9])", rest)
        if match:
            scale, rest = key, rest[match.end():].lstrip()
            break
    for key, pattern in UNITS:
        if re.match("(?:" + pattern + r")(?![a-zčćžšđ0-9])", rest):
            return scale + key
    code = re.search(r"\b(eur|usd|hrk)\s*$", before)
    if code:
        return scale + code[1]
    return scale + {"€": "eur", "$": "usd"}.get(before.rstrip()[-1:], "")


def _denominator(right):
    tail = re.sub(r"^\s*(?:%|posto|per ?cent)\s+(?:(?:od|of|the|all|total|ukupn[a-z]+|svih) )*", "", right)
    if right != tail:
        for unit, pat in (("gdp", r"bdp|gdp"), ("votes", r"glasova|votes"),
                          ("respondents", r"ispitanika|respondents"),
                          ("population", r"stanovništva|population")):
            if re.match("(?:" + pat + r")(?![a-zčćžšđ])", tail):
                return unit
    return ""


def _facts(text):
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"\((?:[^()\n]{1,120},\s*)?(?:19|20)\d\d[a-z]?(?:\s*:\s*[^()]{1,35})?\)", "", text)
    for clause in re.split(BOUNDARY, re.sub(r"[^\S\n]+", " ", text)):
        # No context crosses a quote or sentence boundary.
        for m in re.finditer(NUM, clause):
            left = clause[max(0, m.start()-105):m.start()]
            right = clause[m.end():m.end()+85]
            unit = _unit(left, right)
            start = re.search(BASE, left)
            if not unit and start and not (re.fullmatch(YEAR, m[0]) or re.fullmatch(YEAR, start[1])):
                unit = "count"
            if not unit or (unit == "g" and re.fullmatch(YEAR, m[0])):
                continue
            baseline = ""
            if start:
                baseline = _canonical(start[1]) + ":" + (_unit("", start[2]) or unit)
            scope = re.split(r", |\s+(?:a|dok|while|whereas) ", left)[-1]
            directions = [(hit.start(), key) for key, pattern in DIRECTIONS
                          for hit in re.finditer(r"(?<![a-zčćžšđ])(?:" + pattern + r")(?![a-zčćžšđ0-9])", scope)]
            direction = max(directions)[1] if directions else ""
            if not direction and re.match(r"\s*(?:%|posto)?\s*(?:više|već[aie]|viš[aie]|more|higher|greater)(?![a-z])", right):
                direction = "up"
            if not direction and re.match(r"\s*(?:%|posto)?\s*(?:manj[aie]|less|lower|smaller)(?![a-z])", right):
                direction = "down"
            reference = re.search(RELATIVE, scope + " # " + right.split(", ")[0])
            years = re.findall(YEAR, re.sub(RELATIVE, "", left))
            suffix = re.match(r"^[^\d,;]{0,35}?\b(?:u|in|za|for) (" + YEAR + r")", right)
            year = suffix[1] if suffix else years[-1] if years else ""
            if start and not direction:
                first, last = float(_canonical(start[1])), float(_canonical(m[0]))
                direction = "up" if last > first else "down" if last < first else ""
            if re.search(r"(?:^| )(?:s|sa|od|from) $", left) and re.match(
                    r"^[^\d,;]{0,28}?\s+(?:na|do|to) [+-]?\d", right):
                direction = ""
            if direction in ("up", "down"):
                if re.search(r"(?:^| )(?:nije|nisu|ne|not|never) (?:[a-zčćžšđ]+ ){0,2}", scope):
                    direction = "not-" + direction
                if not start:
                    if re.search(r"(?:^| )(?:na|to) $", scope):
                        baseline = "level"
                    elif re.search(r"(?:^| )(?:za|by) $", scope):
                        baseline = "delta"
            yield (_canonical(m[0]), unit, direction, year, baseline + ("@" + reference[1] if reference else ""),
                   _denominator(right) if unit == "pct" else "")


def numeric_reasons(claim: str, excerpt: str) -> list[str]:
    """Require one observation to satisfy every explicit qualifier together."""
    if not excerpt.strip():
        return []
    wanted = list(_facts(claim))
    if not wanted:
        return []
    observations = list(_facts(excerpt))
    flags = set()
    for fact in wanted:
        pool = [o for o in observations if o[:2] == fact[:2] and (not fact[5] or fact[5] == o[5])]
        if not pool:
            flags.add(NUMERIC_REASONS[0])
            continue
        for i in (2, 3, 4):
            if fact[i]:
                match = [o for o in pool if o[i] == fact[i]]
                if not match:
                    flags.add(NUMERIC_REASONS[i-1])
                else:
                    pool = match
    return [reason for reason in NUMERIC_REASONS if reason in flags]
