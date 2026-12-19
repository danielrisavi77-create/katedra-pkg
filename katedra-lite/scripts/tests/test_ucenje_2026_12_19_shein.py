#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ograde za sesiju 19. 12. 2026. (seminar SHEIN, VMMK Knin, Marketing i poslovna komunikacija).

  K185  check_ai_style nije vidio podebljane oznake na početku odlomka
        („**Segmenti kupaca.** …” 9× u 4.2); naručiteljica je tražila da se maknu.
Testovi gledaju ponašanje na sintetskim dokumentima, ne tekst datoteka.
"""
import json
import os
import subprocess
import sys
import tempfile

TU = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(TU)
sys.path.insert(0, SCRIPTS)

PALO, SVE = [], []


def check(naziv, uvjet, detalj=""):
    SVE.append(naziv)
    print("  %-8s %s" % ("✓" if uvjet else "✗ FAIL", naziv))
    if not uvjet:
        PALO.append(naziv)
        if detalj:
            print("           detalj: %r" % (detalj,))


PROZA = ("SHEIN se prvenstveno obraća mladim potrošačima koji su osjetljivi na cijenu i modu otkrivaju "
         "na društvenim mrežama, pa je ponuda prilagođena upravo njihovim navikama (Autor, 2023.).")


def k185():
    import check_ai_style as S
    with tempfile.TemporaryDirectory() as tmp:
        md = os.path.join(tmp, "04.md")
        with open(md, "w", encoding="utf8") as f:
            f.write("# 4. Poslovni model\n\n**Tablica 2. Ključni pokazatelji**\n\n"
                    f"**Segmenti kupaca.** {PROZA}\n\n**Ponuda vrijednosti.** {PROZA}\n\n"
                    f"**Kanali:** {PROZA}\n\n**Ključne riječi:** poslovni model, SHEIN\n\n{PROZA}\n")
        o = S.podebljane_oznake(md)
        check("K185: tri oznake u markdownu", o == ["Segmenti kupaca", "Ponuda vrijednosti", "Kanali"], o)
        n = S.nalaz_oznaka(o)
        check("K185: tri i više oznaka je ✗ (greška)", n and n[0][0] == "x", n)
        check("K185: jedna oznaka je ⚠", S.nalaz_oznaka(["X"])[0][0] == "!")
        check("K185: bez oznaka nema nalaza", S.nalaz_oznaka([]) == [])

        from docx import Document
        d = Document()
        d.add_heading("4. Poslovni model", 1)
        p = d.add_paragraph(); r = p.add_run("Segmenti kupaca. "); r.bold = True; p.add_run(PROZA)
        p = d.add_paragraph(); r = p.add_run("Tablica 2. Ključni pokazatelji"); r.bold = True
        p = d.add_paragraph(); r = p.add_run("Važno"); r.bold = True; p.add_run(" je " + PROZA)
        d.add_paragraph(PROZA)
        dx = os.path.join(tmp, "rad.docx"); d.save(dx)
        o = S.podebljane_oznake(dx)
        check("K185: u .docx-u oznaka „Segmenti kupaca.” se vidi", o == ["Segmenti kupaca"], o)

        # cijeli CLI: --json nosi popis, izlazni kod 1 na tri oznake
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "check_ai_style.py"), md, "--json"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=tmp,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        try:
            j = json.loads(r.stdout)
        except ValueError:
            j = {}
        check("K185: --json sadrži podebljane_oznake", j.get("podebljane_oznake") == ["Segmenti kupaca", "Ponuda vrijednosti", "Kanali"],
              (r.stdout[-300:], r.stderr[-300:]))


def main():
    for t in (k185,):
        try:
            t()
        except Exception as e:  # pad testa je pad, ne preskok
            check(f"{t.__name__}: iznimka", False, repr(e))
    print(f"\n{len(SVE) - len(PALO)}/{len(SVE)} prošlo")
    return 1 if PALO else 0


if __name__ == "__main__":
    sys.exit(main())
