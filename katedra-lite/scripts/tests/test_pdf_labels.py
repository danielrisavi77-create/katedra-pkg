import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_ingest import _printed_labels, _pdf_pages


class PrintedLabels(unittest.TestCase):
    def test_preliminary_pages(self):
        pages = ["naslov", "V\nSadržaj"] + [f" {i}\ntekst" for i in range(1, 5)]
        self.assertEqual(_printed_labels(pages), [None, None, "1", "2", "3", "4"])

    def test_conflict_and_isolated_numbers(self):
        self.assertEqual(_printed_labels(["a\n1", "b\n2", "c\n3", "d\n24"]), ["1", "2", "3", None])
        self.assertEqual(_printed_labels([f"{i}\nx\n{i+5}" for i in range(1,4)]), [None]*3)


class DabarPages(unittest.TestCase):
    cover = ("Diplomski rad\nPermanent link / Trajna poveznica:\n"
             "https://urn.nsk.hr/urn:nbn:hr:148:000000\n"
             "Download date / Datum preuzimanja: 2026-01-01\nRepository / Repozitorij:")

    def pages(self, texts, labels=None):
        reader = SimpleNamespace(
            trailer={"/Root": {"/PageLabels": {}} if labels else {}}, page_labels=labels,
            pages=[SimpleNamespace(extract_text=lambda t=t: t) for t in texts])
        with patch.dict(sys.modules, {"pypdf": SimpleNamespace(PdfReader=lambda path: reader)}):
            return _pdf_pages(Path("rad.pdf"))[0]

    def test_cover_and_cv_removed_after_label_detection(self):
        texts = [self.cover, "V\nSadržaj\nŽIVOTOPIS STUDENTICE .... 59",
                 "57\nTekst spominje životopis.", "58\nPopis grafikona",
                 "59 \n \nŽIVOTOPIS STUDENTICE \nOSOBNI PODACI"]
        pages = self.pages(texts)
        self.assertEqual(pages, [(2, None, texts[1]), (3, "57", texts[2]), (4, "58", texts[3])])

    def test_appendix_and_explicit_labels_keep_original_indices(self):
        texts = [self.cover, "Sažetak", "10. Životopis autora\nOsobni podaci", "Prilozi"]
        self.assertEqual(self.pages(texts, ["i", "ii", "37", "38"]),
                         [(2, "ii", "Sažetak"), (4, "38", "Prilozi")])

    def test_fsb_margins_and_labels(self):
        pages = [f"Ime Prezime Diplomski rad \nFakultet strojarstva i brodogradnje  {n} \nNalaz" for n in range(7, 10)]
        self.assertEqual(self.pages([self.cover, *pages]),
                         [(2, "7", "Nalaz"), (3, "8", "Nalaz"), (4, "9", "Nalaz")])

    def test_other_pdf_keeps_all_pages_even_with_urn_or_cv(self):
        texts = ["Permanent link / Trajna poveznica: https://urn.nsk.hr/urn:nbn:hr:148:000000",
                 "Životopis\nPodaci", "Prilozi"]
        self.assertEqual(self.pages(texts), [(i, None, t) for i, t in enumerate(texts, 1)])


if __name__ == "__main__":
    unittest.main()
