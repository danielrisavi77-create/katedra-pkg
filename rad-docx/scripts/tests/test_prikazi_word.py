#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ograde za prikazi_word.py (seminar SHEIN, VMMK Knin, 19. 12. 2026.; rad-docx 28–30).

  K28  izvorni grafikon iz python-pptx nosi negativne c:axId → nakon ugradnje svi ≥ 0
  K29  oznake podataka u hrvatskom radu s decimalnom točkom → tekst „41,8”, NBSP pred „%”
  K30  Canvas numeriran po Osterwalderu (8, 7, 2, 4, 1 slijeva) → brojevi redom čitanja
  +    sheme su Word tablice, nema PNG-a; grafikon ima ugrađenu xlsx tablicu bez autora alata
"""
import os
import re
import sys
import tempfile
import zipfile

TU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TU))
import prikazi_word as PW  # noqa: E402

PALO, SVE = [], []


def check(naziv, uvjet, detalj=""):
    SVE.append(naziv)
    print("  %-8s %s" % ("✓" if uvjet else "✗ FAIL", naziv))
    if not uvjet:
        PALO.append(naziv)
        if detalj:
            print("           detalj: %r" % (detalj,))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        izlaz = os.path.join(tmp, "demo.docx")
        PW.demo(izlaz)
        with zipfile.ZipFile(izlaz) as zz:  # Windows ne briše otvorenu datoteku
            sadrzaj = {n: zz.read(n) for n in zz.namelist()}
        with open(izlaz, "rb") as fh:
            sadrzaj_docx = fh.read()

        class _Z:
            def namelist(self):
                return list(sadrzaj)

            def read(self, n):
                return sadrzaj[n]
        z = _Z()
        imena = z.namelist()
        doc = z.read("word/document.xml").decode("utf-8")
        check("sheme su tablice, nema slika u word/media", not any(n.startswith("word/media/") for n in imena), imena)
        check("grafikon je izvorni dio paketa", "word/charts/chart1.xml" in imena, imena)
        check("grafikon ima ugrađenu xlsx tablicu", any(n.startswith("word/embeddings/") for n in imena), imena)
        rels = z.read("word/charts/_rels/chart1.xml.rels").decode()
        check("relacija grafikona vodi na ugrađenu tablicu", "../embeddings/Microsoft_Excel_Worksheet1.xlsx" in rels, rels)
        ch = z.read("word/charts/chart1.xml").decode("utf-8")
        ids = [int(x) for x in re.findall(r'<c:(?:axId|crossAx) val="(-?\d+)"', ch)]
        check("K28: svi c:axId i c:crossAx su nenegativni", ids and min(ids) >= 0, ids)
        oznake = re.findall(r"<a:t>([^<]*)</a:t>", ch)
        check("K29: oznake s decimalnim zarezom", {"32,1", "38,7", "41,8"} <= set(oznake), oznake)
        check("K29: nijedna oznaka s decimalnom točkom", not any(re.fullmatch(r"\d+\.\d+", o) for o in oznake), oznake)
        check("K29: hr_broj stavlja NBSP pred jedinicu", PW.hr_broj(41.1, 1, "%") == "41,1\u00a0%")
        check("K29: hr_broj tisuće s točkom", PW.hr_broj(6000, 0) == "6.000")
        check("mjesto [[GRAFIKON:…]] je zamijenjeno", "[[GRAFIKON" not in doc)
        check("zoom u settings ima obavezni percent",
              b"w:percent" in z.read("word/settings.xml") or b"<w:zoom" not in z.read("word/settings.xml"))
        from io import BytesIO
        xz = zipfile.ZipFile(BytesIO(z.read("word/embeddings/Microsoft_Excel_Worksheet1.xlsx")))
        core = xz.read("docProps/core.xml").decode() if "docProps/core.xml" in xz.namelist() else ""
        check("ugrađena tablica ne nosi autora alata", not re.search(r"<dc:creator>[^<]+", core), core[:200])
        # K30: prvi broj u svakom bloku Canvasa, redom kojim su ćelije u dokumentu
        from docx import Document
        from io import BytesIO as _B
        t = Document(_B(sadrzaj_docx)).tables[0]
        broj_bloka = {}
        for tc in t._tbl.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tc"):
            tekst = "".join(x.text or "" for x in tc.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
            m = re.match(r"\s*(\d+)\s+(Ključni partneri|Ključne aktivnosti|Ključni resursi|Ponuda vrijednosti|"
                         r"Odnosi s kupcima|Kanali|Segmenti kupaca|Struktura troškova|Tokovi prihoda)", tekst)
            if m:
                broj_bloka[m.group(2)] = int(m.group(1))
        ocekivano = {"Ključni partneri": 1, "Ključne aktivnosti": 2, "Ključni resursi": 3, "Ponuda vrijednosti": 4,
                     "Odnosi s kupcima": 5, "Kanali": 6, "Segmenti kupaca": 7, "Struktura troškova": 8,
                     "Tokovi prihoda": 9}
        check("K30: brojevi blokova u Canvasu idu 1–9 redom čitanja", broj_bloka == ocekivano, broj_bloka)
        check("K30: redoslijed_citanja počinje partnerima, a ne segmentima",
              PW.redoslijed_citanja(PW.BMC_RASPORED)[:3] == ["partneri", "aktivnosti", "resursi"],
              PW.redoslijed_citanja(PW.BMC_RASPORED))
        try:
            PW.shema_bmc(Document(), {"ponuda": ("P", [])})
            check("Canvas bez svih blokova odbija se glasno", False)
        except ValueError:
            check("Canvas bez svih blokova odbija se glasno", True)
    print(f"\n{len(SVE) - len(PALO)}/{len(SVE)} prošlo")
    return 1 if PALO else 0


if __name__ == "__main__":
    sys.exit(main())
