"""Lektin katedra-pack profil (DoctrineProfileHint iz appa) -> katedra-lite resolved_profile.json.

Ustav §3: Katedra nema vlastitu bazu pravila. Zato se profil NE čita iz
katedra-lite/references/fakulteti nego se izvodi iz Lektine projekcije, i nosi
`status: nepotvrdeno` s izvorom "katedra-pack", da nijedan alat ne bi mogao tvrditi
usklađenost na temelju ovog profila. Format (font, margine) namjerno nije preuzet:
skripte forme su u servisu isključene (vidi app.py: ISKLJUCENI_KORACI).
"""
from __future__ import annotations

from typing import Any

CITATION_MAP = {
    "fpzg": "autor-godina", "autor-godina": "autor-godina", "apa": "apa", "apa-hr": "apa-hr",
    "efzg": "apa-hr", "harvard": "harvard", "ieee": "ieee", "vancouver": "vancouver",
    "apa6": "apa", "apa7": "apa", "chicago-author": "autor-godina",
    "pravo-social-author": "autor-godina", "chicago-notes": "legal-footnote",
    "pravo-fusnote": "legal-footnote", "pravo-fusnota": "legal-footnote", "oscola": "legal-footnote",
    "legal-footnote": "legal-footnote", "legal": "legal-footnote",
}


def _citation(hint: dict[str, Any]) -> dict[str, Any]:
    # "stil" je obitelj koju razumije citation_dialects.py. Sačuvaj i izvorni
    # dijalekt jer provjera položaja citata ne dokazuje usklađenost s izdanjem.
    raw = str(hint.get("citation") or "").lower().strip()
    selected = str(hint.get("citationChoice") or "").lower().strip()
    key = selected if raw in ("", "custom") and selected else raw
    style = CITATION_MAP.get(key)
    location = ("fusnota" if style == "legal-footnote" else "tekst") if style else None
    return {
        "izvorni_stil": raw or None,
        "dijalekt": key or None,
        "stil": style,
        "izdanje": {"apa6": 6, "apa7": 7}.get(key),
        "mjesto": location,
        "izvor": hint.get("citationOrigin") if key != raw else ("profil" if raw else None),
    }


def resolved_profile_from_hint(hint: dict[str, Any] | None, unit_id: str, tip: str) -> dict[str, Any]:
    hint = hint or {}
    citation = _citation(hint)
    notes = list(hint.get("manualChecks") or [])[:10]
    if citation["izvorni_stil"] not in CITATION_MAP:
        notes.append("Fakultetski citatni stil nije poznat. Provjera stila nije dostupna, provjeri upute.")
    opseg: dict[str, Any] = {}
    for prefix, field in (("word", "rijeci"), ("page", "stranice")):
        bounds = [hint.get(prefix + suffix) for suffix in ("Min", "Max")]
        # MEF u poljima za riječi šalje opseg sažetka.
        if prefix == "word" and bounds == {"mef-diplomski": [200, 400], "mef-doktorski": [None, 200]}.get(hint.get("id")):
            notes.append("Kratki raspon riječi provjeri za sažetak, ne primjenjuje se na cijeli rad.")
            continue
        if any(value is not None for value in bounds):
            opseg[field] = bounds
    if hint.get("minReferences"):
        opseg["izvori_min"] = hint["minReferences"]
    return {
        "slug": unit_id.replace("/", "-").lower() or "nepoznato",
        "naziv": hint.get("label") or unit_id,
        "status": "nepotvrdeno",
        "izvor": {
            "dokument": "Lekta katedra-pack (informativna projekcija pravila)",
            "napomena_o_dohvatu": f"pack status: {hint.get('status') or 'nepoznat'}; forma se u servisu ne provjerava",
        },
        "citiranje": citation,
        "format": {"lice": "trece-jednina"},
        "struktura": {
            "opseg": {tip: opseg} if opseg else {},
            "obvezni_dijelovi": list(hint.get("sections") or []),
        },
        "metodologija": {"type": "generic"},
        "provenance": {"default": "katedra-pack"},
        "napomene": notes,
    }
