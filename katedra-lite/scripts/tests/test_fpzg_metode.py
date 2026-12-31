"""Smjernice iz obranjenih primjera prate samo pisanje i reviziju profila FPZG."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from ucitavanje import popis, ucitaj_ugovor

GLAS = "references/glas_fpzg.md"


class MetodeFPZG(unittest.TestCase):
    def test_ucitavanje_prema_profilu(self):
        ugovor = ucitaj_ugovor()
        with tempfile.TemporaryDirectory() as kat:
            for slug in ("fpzg", "efzg"):
                (Path(kat) / "resolved_profile.json").write_text(json.dumps({"slug": slug}), encoding="utf-8")
                for mod in ("2", "3"):
                    with self.subTest(slug=slug, mod=mod):
                        refs = {entry["ref"] for entry in popis(ugovor, mod, kat)["treba"]}
                        self.assertEqual(GLAS in refs, slug == "fpzg")

    def test_dvije_metode_i_izvori(self):
        glas = (SCRIPTS.parent / GLAS).read_text(encoding="utf-8")
        teorija, politika = glas.split("**Politička teorija.**")[1].split("**Analiza javne politike.**")
        for tekst, urn, kriteriji in (
            (teorija, "114:575847", ["korpus", "stranicu", "konkurentskim čitanjem"]),
            (politika, "114:957495", ["pravni mandat", "provedbu", "mjerljiv ishod", "usporednu osnovu"]),
        ):
            self.assertIn("https://urn.nsk.hr/urn:nbn:hr:" + urn, tekst)
            for uvjet in kriteriji:
                self.assertIn(uvjet, tekst)


if __name__ == "__main__":
    unittest.main()
