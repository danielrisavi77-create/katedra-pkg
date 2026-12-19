#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ograde za kvarove sa sesije 19. 12. 2026. (seminarski rad, Veleučilište
„Marko Marulić" u Kninu, Harvard u hrvatskom obliku „Prezime, I. (2015.a):").

Prvi prolaz gatea s profilom `veleknin` dao je 6 nalaza, od kojih su 4 bila lažna:
  K181  citation_dialects: „(DZS, 2025.a)" brojan kao „točka iza godine" (44/51 ❌)
  K182  check_paragraphs: stavke numeriranog popisa mjerene kao odlomci (3 lažna ✗)
  K183  check_argument: „Izjava o korištenju AI alata" kao poglavlje bez citata (❌)
  K184  provjeri_literaturu: „Amazon.com, Inc. (2026.a)" kao osoba s punim imenom
        i godinom s točkom (2 ❌ koji blokiraju predaju)
  P     profil veleknin.json prolazi schemu i sije os dijelova (prije: 💥 dijelovi)
Testovi gledaju ponašanje na sintetskim dokumentima, ne tekst datoteka.
"""
import json
import os
import subprocess
import sys
import tempfile

TU = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(TU)
KORIJEN = os.path.dirname(SCRIPTS)
PROFIL = os.path.join(KORIJEN, "references", "fakulteti", "veleknin.json")
sys.path.insert(0, SCRIPTS)

PALO, SVE = [], []


def check(naziv, uvjet, detalj=""):
    SVE.append(naziv)
    print("  %-8s %s" % ("✓" if uvjet else "✗ FAIL", naziv))
    if not uvjet:
        PALO.append(naziv)
        if detalj:
            print("           detalj: %r" % (detalj,))


def pokreni(args, cwd):
    r = subprocess.run([sys.executable] + args, cwd=cwd, capture_output=True,
                       text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def k180():
    import citation_dialects as C
    refs = C.parse_author_year("Prema podacima (DZS, 2025.a) i (Ivić, 2014) te (Perić, 2011.).")
    dot = {r.raw: r.year_has_dot for r in refs}
    check("K181: „2025.a” nije ni s točkom ni bez nje (None)",
          any("2025.a" in k and v is None for k, v in dot.items()), dot)
    check("K181: „2014” je bez točke", any("2014" in k and v is False for k, v in dot.items()), dot)
    check("K181: „2011.” je s točkom", any("2011." in k and v is True for k, v in dot.items()), dot)
    check("K181: ključ zadržava sufiks", any(r.key.endswith("2025a") for r in refs),
          [r.key for r in refs])


def _docx(odlomci):
    from docx import Document
    d = Document()
    d.add_heading("1. Uvod", level=1)
    for stil, tekst in odlomci:
        d.add_paragraph(tekst, style=stil) if stil else d.add_paragraph(tekst)
    f = tempfile.mktemp(suffix=".docx")
    d.save(f)
    return f


def k181():
    dugi = " ".join(["Ovo je rečenica u odlomku koja nosi dovoljno riječi za mjerenje."] * 9)
    f = _docx([(None, dugi), ("List Number", "Koje prilike donosi internetska trgovina?"),
               ("List Number", "Kako regulativa mijenja tržište?"), (None, dugi)])
    kod, izlaz = pokreni([os.path.join(SCRIPTS, "check_paragraphs.py"), f,
                          "--min", "5", "--max", "14"], cwd=tempfile.gettempdir())
    check("K182: stavke popisa nisu odlomci ispod praga",
          "ISPOD" not in izlaz and "prilike" not in izlaz, izlaz[-600:])


def k182():
    import check_argument as A
    check("K183: „Izjava o korištenju AI alata” nije poglavlje tijela",
          A.je_literatura("Izjava o korištenju AI alata"))
    check("K183: „Zaključak” i dalje jest poglavlje tijela", not A.je_literatura("5. Zaključak"))


def k183():
    import provjeri_literaturu as L
    o = {"ime": "inicijal", "primjer": "Rupić, V. (2009): Naslov. Nakladnik, Mjesto.",
         "zavrsna_tocka": True, "tocka_iza_godine": False, "stil": "harvard"}
    check("K184: „Amazon.com, Inc. (2026.a)” je korporativni autor",
          L.je_neosoban("Amazon.com, Inc. (2026.a): Form 10-K. Dostupno na: https://x.y."))
    check("K184: osobni autor ostaje osoban", not L.je_neosoban("Rupić, V. (2009): Naslov."))
    check("K184: „(2015.a)” nije godina s točkom",
          L.provjeri_jedinicu("Ivić, I. (2015.a): Naslov. Zagreb.", o) == [],
          L.provjeri_jedinicu("Ivić, I. (2015.a): Naslov. Zagreb.", o))
    check("K184: „(2015.)” i dalje jest godina s točkom",
          len(L.provjeri_jedinicu("Ivić, I. (2015.): Naslov. Zagreb.", o)) == 1)


def profil():
    import jsonschema
    s = json.load(open(os.path.join(KORIJEN, "references", "fakulteti", "_schema.json"), encoding="utf-8"))
    d = json.load(open(PROFIL, encoding="utf-8"))
    greske = [e.message for e in jsonschema.Draft7Validator(s).iter_errors(d)]
    check("P: veleknin.json prolazi _schema.json", not greske, greske)
    check("P: tablica iznad, izvor ispod", d["struktura"]["prikazi"]["natpis"] == "iznad"
          and d["struktura"]["prikazi"]["izvor_ispod"])
    check("P: autor-godina bez točke iza godine, dvotočka u primjeru",
          d["citiranje"]["tocka_iza_godine"] is False and "(2009):" in d["citiranje"]["popis_primjer"])
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, ".katedra"))
        kod, izlaz = pokreni([os.path.join(SCRIPTS, "dijelovi.py"), "--sij", "--profil", PROFIL,
                              "--tip", "seminarski"], cwd=tmp)
        check("P: os dijelova se sije iz profila (gate „dijelovi” više ne puca)",
              kod == 0 and os.path.exists(os.path.join(tmp, ".katedra", "dijelovi.json")), izlaz[-400:])


def main():
    for t in (k180, k181, k182, k183, profil):
        try:
            t()
        except Exception as e:  # pad testa je pad, ne preskok
            check(f"{t.__name__}: iznimka", False, repr(e))
    print(f"\n{len(SVE) - len(PALO)}/{len(SVE)} prošlo")
    return 1 if PALO else 0


if __name__ == "__main__":
    sys.exit(main())
