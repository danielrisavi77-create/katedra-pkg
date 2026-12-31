"""Granice po studijima i sljedivost izvora za FPZG diplomske radove."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from profile_rules import resolve_profile
from check_rules import provjeri_opseg, OK, LOSE, UPOZ

FACULTIES = SCRIPTS.parent / "references" / "fakulteti"
RULE = "/struktura/opseg/diplomski/rijeci"


class Programi(unittest.TestCase):
    def test_programi(self):
        for program, granice in (
            ("politologija", [10000, 15000]),
            ("novinarstvo", [12000, 15000]),
            ("nacionalna-sigurnost", [10000, 12000]),
        ):
            with self.subTest(program=program):
                args = dict(faculty_dir=FACULTIES, work_type="diplomski")
                explicit = resolve_profile("fpzg", programme=program, **args)
                alias = resolve_profile(program.replace("-", " "), **args)
                self.assertEqual(explicit.profile, alias.profile)
                opseg = explicit.profile["struktura"]["opseg"]["diplomski"]
                self.assertEqual(opseg["rijeci"], granice)
                self.assertEqual(opseg["izvori_min"], 15)
                source = explicit.provenance[RULE]
                if program == "politologija":
                    self.assertIn("Čl. 9.", source["locator"])
                    self.assertIn("fpzg.unizg.hr", source["source"])
                else:
                    self.assertIn(f"fpzg-{program}-diplomski", source["source"])

    def test_nepoznati_program(self):
        profil = resolve_profile("fpzg", faculty_dir=FACULTIES, work_type="diplomski")
        self.assertEqual(profil.provenance[RULE]["type"], "derived")
        self.assertEqual(profil.profile["status"], "nepotvrdeno")

    def test_provjera_opsega(self):
        for program, broj, status in (
            ("politologija", 13000, OK),
            ("politologija", 15001, LOSE),
            ("novinarstvo", 11000, UPOZ),
            ("nacionalna-sigurnost", 13000, UPOZ),
            ("fpzg", 15001, UPOZ),
        ):
            with self.subTest(program=program, broj=broj):
                profil = resolve_profile(program, faculty_dir=FACULTIES, work_type="diplomski")
                izvjestaj = Mock()
                provjeri_opseg(izvjestaj, profil.profile, "diplomski", broj)
                red = next(r for r in izvjestaj.dodaj.call_args_list
                           if r.kwargs["rule_id"] == "struktura.opseg.rijeci")
                self.assertEqual(red.args[3], status)

    def test_shema(self):
        import jsonschema
        root = FACULTIES / "overlays"
        schema = json.loads((root / "_schema.json").read_text(encoding="utf-8"))
        for file in root.glob("fpzg-*.json"):
            jsonschema.validate(json.loads(file.read_text(encoding="utf-8")), schema)


if __name__ == "__main__":
    unittest.main()
