#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ograde za kvar sa sesije 8. 12. 2026. (seminarski rad - studija slučaja,
Veleučilište „Marko Marulić" u Kninu, kolegij Uvod u informacijsku sigurnost, APA 7).

Svaki test gleda ponašanje, ne tekst datoteke (v. test_stari_kvarovi.py, kvar 141):
  K180  check_placeholders: „[Ime Prezime]", „[Naziv studija]",
        „[STUDENT DOPUNJUJE: …]" i „[PROVJERITI: …]" prolazili su kao
        „✅ nijedan placeholder"; legitimne APA/Vancouver oznake vrste izvora
        („[Doctoral dissertation]", „[Internet]", „[sic]") ne smiju pasti.
"""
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


def docx_od(redci):
    from docx import Document
    d = Document()
    for r in redci:
        d.add_paragraph(r)
    f = tempfile.mktemp(suffix=".docx")
    d.save(f)
    return f


def pokreni(put):
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "check_placeholders.py"), put],
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def main():
    print("K180 — placeholderi predloška i radne napomene")
    f = docx_od(["VELEUČILIŠTE „MARKO MARULIĆ“ U KNINU", "[Naziv studija]",
                 "Student: [Ime Prezime]",
                 "U izradi je korišten alat. [STUDENT DOPUNJUJE: koje je dijelove sam "
                 "preradio ili napisao, što je vlastiti doprinos.]",
                 "Uroš, V. (2026.). Uvod u informacijsku sigurnost [nastavni priručnik]. "
                 "[PROVJERITI: nakladnik i mjesto prema naslovnici priručnika.]"])
    kod, ispis = pokreni(f)
    check("K180: rad s četiri placeholdera ne prolazi (exit 1)", kod == 1, (kod, ispis[-300:]))
    for tok in ("[Naziv studija]", "[Ime Prezime]", "[STUDENT DOPUNJUJE:", "[PROVJERITI:"):
        check("K180: prijavljen %s" % tok, tok in ispis, ispis[-400:])

    f = docx_od(["Smith, J. (2020). Naslov [Doctoral dissertation]. Sveučilište.",
                 "Ivić I. Naslov [Internet]. 2020 [citirano 2024 ožu 3].",
                 "Meta. (2025.). Testing [ažurirano 2025.].",
                 "Uroš, V. (2026.). Priručnik [nastavni priručnik].",
                 "On je [sic] to rekao. Podaci [Data set].",
                 "Stranica [Online: pristupljeno 3. 4. 2024.]."])
    kod, ispis = pokreni(f)
    check("K180: APA/Vancouver oznake vrste izvora nisu placeholder (exit 0)",
          kod == 0, ispis[-400:])

    f = docx_od(["Tvrdnja [TREBA IZVOR] i stranica [PROVJERI STR.]."])
    kod, ispis = pokreni(f)
    check("K180: kanonski tokeni i dalje padaju", kod == 1 and "[TREBA IZVOR]" in ispis, ispis[-300:])

    print("\n%d/%d prošlo" % (len(SVE) - len(PALO), len(SVE)))
    return 1 if PALO else 0


if __name__ == "__main__":
    sys.exit(main())
