"""Generate the shared verifier contract from the exact CLI steps used by the app."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'katedra-lite' / 'scripts'))
from gate import FAZE, koraci  # noqa: E402

# Koraci forme: Lektin posao (PRODUCT_CONSTITUTION §1, Katedra CLAUDE.md "no competing DOCX validator").
# Ostaju u Cowork paketu, u servisu se NE POKREĆU: gate.py --iskljuci (kvar 152). Isporučena
# inačica ih je slala kroz --dopusti-preskok, koji oprašta samo korak kojemu FALI ULAZ — s
# izgrađenim rad.docx forma se vrtjela, `literatura` je pukla i audit/predaja su bili `failed`.
ISKLJUCENI_KORACI = {
    "revizije": "ulaz je rukopis iz appa, ne Word datoteka s praćenim izmjenama",
    "reference": "forma: Lekta", "predaja_docx": "forma: Lekta",
    "pravila": "forma: Lekta", "odlomci": "forma: Lekta", "fusnote": "forma: Lekta",
    "literatura": "forma: Lekta", "prikazi": "forma: Lekta", "metapodaci": "forma: Lekta",
    "motor": "rad-audit A-G miješa formu i sadržaj; v1 izlaže samo faze B i C kroz engine.py",
    "motor_audit": "rad-audit A-G miješa formu i sadržaj; v1 izlaže samo faze B i C kroz engine.py",
    # privremeni projekt nema snimki: diff_versions.py bez dvije verzije izlazi s kodom 2 (izmjereno, predaja pukao=1)
    "izmjene": "privremeni projekt nema ranijih snimki; povijest verzija vodi app",
}

def contract():
    context = {"rad": "rad.docx", "kat": ".katedra", "profil": ".katedra/resolved_profile.json",
               "tip": None, "pdf": None}
    phases = {}
    for phase in FAZE:
        steps = koraci(phase, context)
        phases[phase] = {k.kid: k.blokira for k in steps}
        if len(steps) != len(phases[phase]):
            raise ValueError(f"Duplicirani ID u fazi {phase}")
    return {"schemaVersion": 1, "excluded": ISKLJUCENI_KORACI, "phases": phases}


if __name__ == "__main__":
    print(json.dumps(contract(), ensure_ascii=False, indent=2))
