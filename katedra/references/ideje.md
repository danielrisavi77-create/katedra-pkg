# Ideje — nalazi bez dokaza

Čekaonica, ne katalog. Ovdje stoji ono što izgleda kao kvar, ali još nema dokument koji ga
dokazuje. Kad se pojavi drugi slučaj, ideja se seli u `zamke.md` po formatu iz `kvar.md`.

Svaki unos nosi datum i ono što bi ga potvrdilo.

---

## 2026-12-19 — seminar SHEIN (VMMK Knin): ostatak koji nije stao u v2.4.6

Prva pojava svake stavke; dokument je `rad-shein` (graditelj `gradi_knin3.py`, python-docx).
Što bi ih potvrdilo: ista pojava u drugom radu ili na `rad-docx/gradi.py`.

- **Invarijante u `provjeri_predaju.py`.** (a) Brojevi stranica u podnožjima PDF-a rastu bez
  prekida (python-docx je kopirao `pgNumType start=1` u svaku sekciju); (b) nijedan odlomak
  tijela nije samo interpunkcija (regex `[^.]` preko `\n`). Danas je to ručni korak u
  rad-orchestrator §1c, stavke 2 i 3.
- **Generički graditelj iz profila** umjesto ručnog graditelja po ustanovi (Knin: tri verzije
  `gradi_knin*.py`). Naslovnica kao niz redaka u profilu, zadnji redak u podnožju.
- **`izmjeri_uzor.py`** — uzor-docx → `.katedra/uzor.json` (font, boje zaglavlja tablica,
  položaj natpisa, stil retka „Izvor:”, dijalekt citiranja, separator fusnota, dijelovi).
  U sesiji izvučeno ručno.
- **`.katedra/odluke_izgleda.json`** — format slika, paleta, SWOT boje, sadržaj bez
  podebljanja, fusnote bez crte; graditelj ih čita da nova sesija ne vrati staro stanje.
- **Zajednička tema rada i prezentacije** (`.katedra/tema.json`): nakon prebojavanja tablica
  prezentacija je ostala u staroj paleti.
- **Brojač korisnikovih ispravaka po kategoriji** u `napredak.py` (ovdje: format 6, slike 4,
  tekst 2, izvori 1, metapodaci 1).
- **Minimalna širina stupca iz najduljeg nedjeljivog tokena** („2014.” se lomio u stupcu
  „Godina”).

---

_(Prije ovog unosa čekaonica je bila prazna. Zadnje preseljeno: „Lažni CITAT BEZ REFERENCE u fazi B" →
`rad-audit/references/zamke.md`, kvar 2, nakon druge pojave 3. 9. 2026.)_
