import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_ai_style as style


class TestPonovljeniUdio(unittest.TestCase):
    def test_samo_upozorenje(self):
        redci = [f"Ukupan je udio u zemlji iznosio {i} posto od svih zabilježenih prijava." for i in range(44)]
        mjere = style.analiza(redci)
        self.assertGreater(mjere["ponovljeni_udio"], 0.9)
        self.assertTrue(any(r == "!" and "Ponovljeni nizovi" in poruka for r, poruka, _ in style.nalazi(mjere)))
        self.assertEqual(style.ponovljeni_udio(" ".join(redci[:3])), 0)
        self.assertEqual(style.ponovljeni_udio("12 " * 450), 0)
