"""Lokalni pregled kompatibilnosti dvaju repozitorija, bez mreže i pisanja."""
import argparse
import json
from pathlib import Path
import sys

from pack_profile import resolved_profile_from_hint

SERVICE = Path(__file__).resolve().parent
LITE = SERVICE.parent / "katedra-lite"
sys.path.insert(0, str(LITE / "scripts"))
from profile_rules import resolve_profile


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(web):
    contract = SERVICE / "gate-contract.json"
    if contract.read_bytes() != (web / "lib/agents/gate-contract.json").read_bytes():
        raise ValueError("Različite verzije pravila provjere koraka")
    pack = read(web / "public/katedra-pack.json")
    profiles = {p["id"]: p for p in pack["profiles"]}
    if not profiles or len(profiles) != pack["meta"]["counts"]["profiles"]:
        raise ValueError("Profil nedostaje ili je dupliciran")
    for key, p in profiles.items():
        profile = resolved_profile_from_hint(p, p["unitId"], "diplomski")
        citation = profile["citiranje"]
        style = p.get("citation")
        if citation["izvorni_stil"] != style or (style not in (None, "custom") and not citation["stil"]):
            raise ValueError(f"{key}: nepodržana oznaka citiranja {style}")
        if style in ("chicago-notes", "pravo-fusnote") and citation["mjesto"] != "fusnota":
            raise ValueError(f"{key}: potrebna fusnota")
    for programme in ("politologija", "novinarstvo", "nacionalna-sigurnost"):
        p = profiles[f"fpzg-{programme}-diplomski"]
        resolved = resolve_profile(programme, faculty_dir=LITE / "references/fakulteti",
                                   work_type="diplomski").profile
        limits = resolved["struktura"]["opseg"]["diplomski"]
        if (limits["rijeci"] != [p["wordMin"], p["wordMax"]] or
                limits["izvori_min"] != p["minReferences"]):
            raise ValueError(f"FPZG {programme}: razlika u opsegu ili broju izvora")
    print(f"OK: ugovor provjera, {len(profiles)} profila, 3 programa FPZG-a")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("web", type=Path, nargs="?", default=SERVICE.parents[1] / "katedra")
    check(parser.parse_args().web)
