"""Public contract for offline locator triage, independent of any benchmark."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from passage_audit import audit_passage


class PassageAudit(unittest.TestCase):
    source = {"id": "test", "authors": "Novak, Ivan", "year": "2021"}

    def audit(self, claim, pages=None, text="", **metadata):
        return audit_passage(claim, self.source, {
            "url": "https://example.org", "title": "Knjiga", "sha256": "abc",
            "pages": pages or [], "text": text, "metadata": metadata,
        })

    def test_printed_distinct_from_physical(self):
        pages = ["naslov", "1\nUvod", "2\nPrikupljeno je 19   odgovora.", "3\nDodatak"]
        out = self.audit("Prikupljeno je 19 odgovora (Novak, 2021: 2).", pages)
        self.assertEqual(out["status"], "located")
        self.assertEqual(out["physical_pages"], [3])
        self.assertIn(out["raw_excerpt"], pages[2])
        self.assertIn("19   odgovora", out["raw_excerpt"])
        self.assertFalse(out["semantic_verified"])
        self.assertEqual(out["sha256"], "abc")
        self.assertEqual(self.audit("Uvod (Novak, 2021, PDF 2).", pages)["physical_pages"], [2])

    def test_no_physical_fallback_or_duplicate(self):
        pages = ["Prikaz", "Drugo"]
        self.assertEqual(self.audit("Prikaz (Novak, 2021: 1)", pages)["status"], "unresolved")
        result = self.audit("Prikaz (Novak, 2021: 1)", pages, page_labels=["1", "1"])
        self.assertIn("ambiguous_printed_page", result["reasons"])

    def test_margins_and_metadata(self):
        pages = ["12   Naziv\nTekst", "Naziv   13\nPrikaz", "14   Naziv\nDodatak"]
        out = self.audit("Novak (2021, 13–14) daje prikaz.", pages)
        self.assertEqual(out["physical_pages"], [2, 3])
        self.assertIn("running_margin_label", out["reasons"])
        out = self.audit("Prikaz (Novak, 2021: 2514)", ["Prikaz"], page_labels=["2514"])
        self.assertEqual(out["physical_pages"], [1])

    def test_bad_ranges_and_empty_page(self):
        for locator in ["PDF 0", "PDF 1", "PDF 2", "PDF 2–1", "PDF 1–99999"]:
            with self.subTest(locator=locator):
                self.assertEqual(self.audit("Tekst (Novak, 2021, "+locator+")", [""])["status"], "unresolved")
        out = self.audit("Podatak (Novak, 2021, PDF 1–2)", ["Podatak"])
        self.assertEqual(out["status"], "review")
        self.assertIn("pdf_page_not_found", out["reasons"])

    def test_edition_and_same_year(self):
        text = "Uzorak (Horvat, 2021: PDF 1, Novak, 2021: PDF 2)."
        out = self.audit(text, ["Prvi", "Uzorak"])
        self.assertEqual(out["physical_pages"], [2])
        self.assertIn("multiple_citations", out["reasons"])
        for author in ["Novaković, 2021", "Novak, 2021a", "Novak, 2022"]:
            self.assertEqual(self.audit("Uzorak ("+author+": PDF 1)", ["Uzorak"])["status"], "unresolved")

    def test_article_boundaries(self):
        law = "Članak 3. ........ 12\nČlanak 3.\nPravo na 12 dana.\nČlanak 4.\nRok 25 dana."
        out = self.audit("Rok 25 dana (Novak, 2021, čl. 3.).", text=law)
        self.assertEqual(out["missing_numbers"], ["25"])
        self.assertNotIn("25", out["excerpt"])
        out = self.audit("Pravo (Novak, 2021, čl. 3. st. 1.).", text=law)
        self.assertIn("subdivision_needs_review", out["reasons"])
        self.assertEqual(self.audit("Čl. 3.", text=law+"\nČlanak 3.\nPonovno")["status"], "unresolved")

    def test_series_and_roman_articles(self):
        out = self.audit("Navod (Novak, 2021, čl. 2–3 i 5).",
                         text="Article 2\nPrvo\nArticle 3\nDrugo\nArticle 5\nNavod")
        self.assertEqual(out["status"], "located")
        out = self.audit("Opis (Novak, 2021, čl. IV).", text="Article IV\nOpis članka.")
        self.assertIn("Opis", out["excerpt"])

    def test_weak_anchors_never_located(self):
        for locator, raw in [("str. 15", "[Page 15] Uvodni odlomak"),
                             ("Metoda", "Metoda\nUvodni odlomak"),
                             ("tablica 6", "Tablica 6. Uvodni odlomak")]:
            out = self.audit("Uvodni odlomak (Novak, 2021, "+locator+")", text=raw)
            self.assertEqual(out["status"], "review")
            self.assertIn(out["raw_excerpt"], raw)

    def test_number_context(self):
        out = self.audit("Promjena 12,5 i 11 345 (Novak, 2021, PDF 1)", ["Promjena 12.5 i 11345"])
        self.assertEqual(out["missing_numbers"], [])
        out = self.audit("Uzorak 12 (Novak, 2021, PDF 1)", ["Uzorak 112"])
        self.assertEqual(out["missing_numbers"], ["12"])
        self.assertIn("numbers_not_found", out["reasons"])

    def test_no_semantic_pass_even_when_verbatim(self):
        claim = "Ovo dokazuje da svaki odgovor uzrokuje promjenu."
        out = self.audit(claim+" (Novak, 2021, PDF 1)", [claim])
        self.assertFalse(out["semantic_verified"])
        self.assertEqual(out["status"], "review")
        for reason in ["universal_claim", "strong_inference", "causal_claim"]:
            self.assertIn(reason, out["reasons"])

    def test_missing_locator_or_document(self):
        self.assertEqual(self.audit("Nema uputnice", ["Nema uputnice"])["status"], "unresolved")
        self.assertIn("missing_document", self.audit("Podatak (Novak, 2021: 4)")["reasons"])

    def test_cli_batch(self):
        row = dict(text="Riječi (Novak, 2021: PDF 1)", source=self.source, document={"pages": ["Riječi"]})
        proc = subprocess.run([sys.executable, str(SCRIPTS/"passage_audit.py")],
                              input=json.dumps([row]), capture_output=True, text=True, check=True,
                              encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING":"utf-8"})
        self.assertEqual(json.loads(proc.stdout), [audit_passage(**row)])

    def test_year_like_and_very_high_page(self):
        for label in ["1234", "2010", "2514"]:
            out = self.audit(f"Rasprava (Novak, 2021: {label})", ["Rasprava"], page_labels=[label])
            self.assertEqual(out["status"], "located")

    def test_percentage_and_negation_require_review(self):
        out = self.audit("Riječ je o 34 % (Novak, 2021: PDF 1)", ["Nije riječ o 34 sudionika."])
        self.assertIn("percentage_context_not_found", out["reasons"])
        self.assertIn("possible_negation_mismatch", out["reasons"])

    def test_same_year_different_issue_and_date(self):
        source = dict(self.source, title="Zapisnik od 12. rujna 2021.")
        doc = {"pages": ["Prvi", "Drugi"]}
        claim = "Prvi (Novak, 2021, 12. rujna, PDF 1). Drugi (Novak, 2021, 3. lipnja, PDF 2)."
        self.assertEqual(audit_passage(claim, source, doc)["physical_pages"], [1])
        source = dict(self.source, title="Zakon, NN 21/21")
        claim = "Prvi (Novak, 2021, NN 21/21, PDF 1). Drugi (Novak, 2021, NN 5/21, PDF 2)."
        self.assertEqual(audit_passage(claim, source, doc)["physical_pages"], [1])

    def test_candidates_are_local_and_append_only(self):
        parts = ["kept"]
        raw = "Članak 7.\nČlanak 8.\nČlanak 7.\nPravo na dopunu.\nČlanak 8.\nDrugo pravo."
        out = audit_passage("Pravo (Novak, 2021, čl. 7.)", self.source, {"text": raw}, candidates=parts)
        self.assertEqual(parts, ["kept", "Pravo na dopunu"])
        self.assertIn(out["raw_excerpt"], raw)

    def test_technical_footer_and_page_of_total(self):
        for pages in [
            [f"Dokaz\n{j}\nTechnical footer" for j in (5, 6, 7)],
            [f"Dokaz\nEdition 6   p. {j}/3" for j in (1, 2, 3)],
            [f"{j}           Dokaz\nDrugo" for j in (1, 2, 3)],
        ]:
            n = 6 if "footer" in pages[0] else 2
            out = self.audit(f"Dokaz (Novak, 2021: {n})", pages)
            self.assertEqual(out["physical_pages"], [2])
            self.assertIn("running_margin_label", out["reasons"])

    def test_printed_label_gap_requires_two_adjacent_pairs(self):
        pages = [f"Tekst\n{x}" for x in [80, 81, "?", 83, 84]]
        out = self.audit("Tekst (Novak, 2021: 82)", pages)
        self.assertEqual(out["status"], "unresolved")  # no confirmed sequence
        out = self.audit("Tekst (Novak, 2021: 82)", ["Uvod\n79", *pages, "Zaključak\n85"])
        self.assertIn("bracketed_page_gap", out["reasons"])
        self.assertEqual(out["physical_pages"], [4])

    def test_literal_metadata_and_section(self):
        raw = "Sažetak\n" + "Sadržaj prikazan u pregledu. "*6 + "\n2.2 Naslov\nDokaz\n2.3 Iduće\nDrugo"
        out = self.audit("Sadržaj (Novak, 2021: opis)", text=raw, description=raw.splitlines()[1])
        self.assertIn("secondary_anchor", out["reasons"])
        self.assertIn(out["raw_excerpt"], raw)
        self.assertEqual(self.audit("Opis (Novak, 2021: opis)", text="nepovezano",
                                    description=raw)["status"], "unresolved")
        out = self.audit("Dokaz (Novak, 2021: odj. 2.2)", text=raw)
        self.assertIn("Dokaz", out["excerpt"])
        self.assertNotIn("Drugo", out["excerpt"])

    def test_law_section_and_repeated_article(self):
        raw = "Section 9\nHeading\n9 Eligibility\n(1) Eligible individuals."
        out = self.audit("Eligible (Novak, 2021: čl. 9)", text=raw)
        self.assertIn("section_instead_of_article", out["reasons"])
        out = self.audit("Eligible (Novak, 2021: čl. 9)", text=raw.replace("Section 9", "Section 8"))
        self.assertEqual(out["status"], "unresolved")

    def test_institutional_alias_and_dotted_year(self):
        for short in ('MKT','Mkt.gov.hr'):
            source=dict(self.source,authors=short+' (Ministarstvo kulture i turizma)')
            doc={'pages':['Pogrešno','Važan podatak'],'metadata':{'page_labels':['10','11']}}
            for name in (short,'Ministarstvo kulture i turizma'):
                out=audit_passage('Važan podatak ('+name+', 2021.: 11).',source,doc)
                self.assertEqual([2],out['physical_pages'])
            self.assertFalse(audit_passage('Podatak ('+short+'x, 2021: 11).',source,doc)['excerpt'])

    def test_domain_author_never_inherits_a_neighbouring_edition(self):
        text='Podatak (Agency.gov.hr, 2020; Office.gov.hr, 2021: PDF 1).'
        doc={'pages':['Podatak']}
        source=dict(self.source,authors='Agency.gov.hr')
        self.assertFalse(audit_passage(text,source,doc)['excerpt'])
        out=audit_passage(text,dict(source,authors='Office.gov.hr'),doc)
        self.assertEqual([1],out['physical_pages'])
