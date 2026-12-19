#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prikazi koje korisnik može uređivati u Wordu: sheme kao tablice, grafikoni kao izvorni grafikoni.

Zašto postoji
-------------
Seminar SHEIN (VMMK Knin, 19. 12. 2026.): slike rađene u matplotlibu korisnica je
odbila dvaput („ova slika mi se apsolutno ne sviđa”, „neki drugi format”), a tek je
na izravno pitanje izabrala **uređivo u Wordu**. Uz to su se pojavila tri kvara koja
ovaj modul zatvara konstrukcijom (rad-docx 28–30):

  · python-pptx piše negativne `c:axId`, što shema ne dopušta (Word nudi popravak);
  · oznake podataka u hrvatskom radu ispisivale su „32.1” umjesto „32,1”;
  · Business Model Canvas numeriran po Osterwalderu čitao se slijeva nadesno kao
    8, 7, 2, 4, 1, pa je korisnica tražila da brojevi idu redom čitanja.

Što daje
--------
  shema_bmc(doc, blokovi)        Canvas od devet blokova kao Word tablica; brojevi se
                                 dodjeljuju SAMI, redom čitanja (slijeva nadesno, odozgo)
  shema_proces(doc, koraci, …)   koraci sa strelicama, grananje ishoda, povratna veza
  oznaka_grafikona(doc, kljuc)   odlomak-mjesto „[[GRAFIKON:kljuc]]” u tijelu
  ugradi_grafikone(ulaz, izlaz, specifikacije)
                                 zamijeni mjesta izvornim Word grafikonima s ugrađenim
                                 podacima (dvoklik u Wordu → Uredi podatke)
  hr_broj(x, decimale, jedinica) „41,1 %” s nerazbijenim razmakom

Grafikon se zadaje rječnikom:
  {"vrsta": "stupci" | "vodoravni" | "linija", "kategorije": [...], "vrijednosti": [...],
   "naslov": "…" (u grafikonu; inače naslov ide u natpis iznad), "jedinica": "%" | "",
   "decimale": 1, "istakni": indeks | None, "sirina_cm": 16, "visina_cm": 6}

    python3 prikazi_word.py demo izlaz.docx
    python3 prikazi_word.py ugradi rad.docx grafikoni.json --izlaz rad_s_grafikonima.docx
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile

try:
    from docx import Document
    from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
except ImportError:  # pragma: no cover
    sys.exit("nedostaje python-docx")

FONT = "Times New Roman"
NBSP = "\u00a0"
# Zadana paleta: crveno-narančasta (seminar SHEIN). Profil ili korisnik je smiju zamijeniti.
PALETA = {"glavna": "D4592A", "tamna": "8E2F12", "srednja": "EE9A6E", "siva": "CFC6BF",
          "tinta": "2B2522", "mreza": "E7E1DC", "blijeda": "FDF0E8", "pijesak": "F2EEEA",
          "opis": "6B625C", "zeleno_poz": "E3EEDC", "zeleno_tx": "3F6B2F",
          "crveno_poz": "F6DCD8", "crveno_tx": "A93226"}

# Raspored Canvasa: ključ → ((redak, stupac) gore-lijevo, (redak, stupac) dolje-desno) u mreži 3×10.
BMC_RASPORED = {"partneri": ((0, 0), (1, 1)), "aktivnosti": ((0, 2), (0, 3)), "resursi": ((1, 2), (1, 3)),
                "ponuda": ((0, 4), (1, 5)), "odnosi": ((0, 6), (0, 7)), "kanali": ((1, 6), (1, 7)),
                "segmenti": ((0, 8), (1, 9)), "troskovi": ((2, 0), (2, 4)), "prihodi": ((2, 5), (2, 9))}
BMC_TRZISNI = {"ponuda", "odnosi", "kanali", "segmenti", "prihodi"}


def redoslijed_citanja(raspored: dict) -> list[str]:
    """Ključevi poredani kako ih oko čita: po stupcu gornjeg lijevog kuta unutar
    istog vodoravnog pojasa, pojasi odozgo prema dolje. Blok koji se proteže kroz
    više redaka pripada pojasu u kojem počinje (kvar rad-docx 30)."""
    pojasi: dict[int, list] = {}
    for k, ((r1, c1), (r2, _c2)) in raspored.items():
        # pojas = najviši redak bloka; blokovi koji počinju u retku 1 a stoje ispod
        # bloka iz retka 0 u istom stupcu čitaju se odmah iza njega
        pojasi.setdefault(0 if r1 < 2 else r1, []).append((c1, r1, k))
    out = []
    for p in sorted(pojasi):
        out += [k for _c, _r, k in sorted(pojasi[p])]
    return out


def hr_broj(x: float, decimale: int = 1, jedinica: str = "") -> str:
    """Broj u hrvatskom zapisu: decimalni zarez, točka za tisuće, NBSP pred jedinicom."""
    s = f"{x:,.{decimale}f}".replace(",", "\u0001").replace(".", ",").replace("\u0001", ".")
    return f"{s}{NBSP}{jedinica}" if jedinica else s


# ------------------------------------------------------------------ Word tablice

def _run(p, text, size, bold=False, italic=False, color="2B2522"):
    r = p.add_run(text)
    r.font.name = FONT
    r.font.size = Pt(size)
    r.bold, r.italic = bold, italic
    r.font.color.rgb = RGBColor.from_string(color)
    r._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
    return r


def _ispuna(cell, boja):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), boja)
    va = tcPr.find(qn("w:vAlign"))  # shema: shd ide PRIJE vAlign
    (va.addprevious(sh) if va is not None else tcPr.append(sh))


def _poravnanje(cell, v):
    tcPr = cell._tc.get_or_add_tcPr()
    va = OxmlElement("w:vAlign"); va.set(qn("w:val"), v); tcPr.append(va)


def _tablica(doc, redaka, stupaca, sirine_cm, razmak="FFFFFF"):
    t = doc.add_table(rows=redaka, cols=stupaca)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    tblPr = t._tbl.tblPr
    rubovi = OxmlElement("w:tblBorders")
    for strana in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement("w:" + strana)
        e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "36"); e.set(qn("w:space"), "0"); e.set(qn("w:color"), razmak)
        rubovi.append(e)
    raspored = OxmlElement("w:tblLayout"); raspored.set(qn("w:type"), "fixed")
    margine = OxmlElement("w:tblCellMar")
    for strana, v in (("top", "70"), ("left", "100"), ("bottom", "70"), ("right", "100")):
        e = OxmlElement("w:" + strana); e.set(qn("w:w"), v); e.set(qn("w:type"), "dxa"); margine.append(e)
    look = tblPr.find(qn("w:tblLook"))  # shema: tblBorders, tblLayout, tblCellMar idu PRIJE tblLook
    for el in (rubovi, raspored, margine):
        (look.addprevious(el) if look is not None else tblPr.append(el))
    for j, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
        gc.set(qn("w:w"), str(int(sirine_cm[j] / 2.54 * 1440)))
    for red in t.rows:
        red._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for j, c in enumerate(red.cells):
            c.width = Cm(sirine_cm[j])
    return t


def _odlomak(cell, prvi=False, poravnanje=WD_ALIGN_PARAGRAPH.LEFT, nakon=1):
    p = cell.paragraphs[0] if prvi else cell.add_paragraph()
    pf = p.paragraph_format
    pf.alignment, pf.space_after, pf.space_before, pf.line_spacing = poravnanje, Pt(nakon), Pt(0), 1.0
    pf.keep_with_next = True
    return p


def shema_bmc(doc, blokovi: dict, paleta: dict | None = None, kurziv: bool = False,
              visine_cm=(2.6, 2.6, 2.1), brojevi: bool = True):
    """blokovi: ključ (iz BMC_RASPORED) → (naslov, [retci]). Brojevi idu redom čitanja."""
    P = {**PALETA, **(paleta or {})}
    nedostaje = set(BMC_RASPORED) - set(blokovi)
    if nedostaje:
        raise ValueError(f"Canvas bez blokova: {sorted(nedostaje)}")
    t = _tablica(doc, 3, 10, [1.6] * 10)
    for i, h in enumerate(visine_cm):
        t.rows[i].height = Cm(h); t.rows[i].height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
    broj = {k: i for i, k in enumerate(redoslijed_citanja(BMC_RASPORED), 1)}
    for kljuc, ((r1, c1), (r2, c2)) in BMC_RASPORED.items():
        cell = t.cell(r1, c1).merge(t.cell(r2, c2)) if (r1, c1) != (r2, c2) else t.cell(r1, c1)
        naslov, retci = blokovi[kljuc]
        istaknut = kljuc == "ponuda"
        _ispuna(cell, P["glavna"] if istaknut else (P["blijeda"] if kljuc in BMC_TRZISNI else P["pijesak"]))
        _poravnanje(cell, "top")
        for visak in cell.paragraphs[1:]:
            visak._p.getparent().remove(visak._p)
        p = _odlomak(cell, prvi=True, nakon=3)
        if brojevi:
            _run(p, f"{broj[kljuc]}  ", 10, True, color="FFFFFF" if istaknut else P["glavna"])
        _run(p, naslov, 10, True, color="FFFFFF" if istaknut else P["tinta"])
        for red in retci:
            _run(_odlomak(cell), red, 8.8, False, kurziv,
                 "FFFFFF" if istaknut else (P["opis"] if kurziv else P["tinta"]))
    return t


def shema_proces(doc, koraci: list, ishodi: list | None = None, povratna: str | None = None,
                 paleta: dict | None = None):
    """koraci: [(naslov, opis)], numerirani 1..n slijeva nadesno; ishodi: [(naslov, opis, 'poz'|'neg')]."""
    P = {**PALETA, **(paleta or {})}
    n = len(koraci)
    stupci = []
    for _ in range(n):
        stupci += [3.05, 0.75]
    if ishodi:
        stupci += [3.6]
    else:
        stupci = stupci[:-1]
    redaka = max(2, len(ishodi or [])) + (1 if povratna else 0)
    t = _tablica(doc, redaka, len(stupci), stupci)
    glavni = redaka - (1 if povratna else 0)
    for k, (naslov, opis) in enumerate(koraci):
        c = t.cell(0, 2 * k).merge(t.cell(glavni - 1, 2 * k))
        _ispuna(c, P["blijeda"]); _poravnanje(c, "center")
        _run(_odlomak(c, True, WD_ALIGN_PARAGRAPH.CENTER, 2), str(k + 1), 16, True, color=P["glavna"])
        _run(_odlomak(c, False, WD_ALIGN_PARAGRAPH.CENTER, 2), naslov, 10, True)
        _run(_odlomak(c, False, WD_ALIGN_PARAGRAPH.CENTER, 0), opis, 8.8, color=P["opis"])
        if k < n - 1 or ishodi:
            a = t.cell(0, 2 * k + 1).merge(t.cell(glavni - 1, 2 * k + 1))
            _poravnanje(a, "center")
            _run(_odlomak(a, True, WD_ALIGN_PARAGRAPH.CENTER, 0), "→", 18, True, color=P["glavna"])
    for r, (naslov, opis, vrsta) in enumerate(ishodi or []):
        c = t.cell(r, len(stupci) - 1)
        poz = vrsta == "poz"
        _ispuna(c, P["zeleno_poz"] if poz else P["crveno_poz"]); _poravnanje(c, "center")
        _run(_odlomak(c, True, WD_ALIGN_PARAGRAPH.CENTER, 1), naslov, 10, True,
             color=P["zeleno_tx"] if poz else P["crveno_tx"])
        _run(_odlomak(c, False, WD_ALIGN_PARAGRAPH.CENTER, 0), opis, 8.8, color=P["opis"])
    for i in range(glavni):
        t.rows[i].height = Cm(1.45); t.rows[i].height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
    if povratna:
        c = t.cell(redaka - 1, 0).merge(t.cell(redaka - 1, len(stupci) - 1))
        _ispuna(c, P["pijesak"]); _poravnanje(c, "center")
        _run(_odlomak(c, True, WD_ALIGN_PARAGRAPH.CENTER, 0), povratna, 9, False, True, P["opis"])
    return t


# ------------------------------------------------------------------ izvorni grafikoni

MJESTO = re.compile(r"^\[\[GRAFIKON:([A-Za-z0-9_\-]+)\]\]$")


def oznaka_grafikona(doc, kljuc: str):
    """Odlomak-mjesto koje ugradi_grafikone zamjenjuje grafikonom."""
    p = doc.add_paragraph(f"[[GRAFIKON:{kljuc}]]")
    p.paragraph_format.keep_with_next = True
    return p


def _grafikon_dijelovi(spec: dict, paleta: dict) -> dict:
    """Napravi grafikon u python-pptx-u i vrati (chart xml, xlsx, veličinu)."""
    try:
        from pptx import Presentation
    except ImportError:
        sys.exit("izvorni grafikoni trebaju python-pptx:  pip install python-pptx")
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor as PRGB
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_MARKER_STYLE
    from pptx.util import Cm as PCm, Pt as PPt

    P = paleta
    vrsta = spec.get("vrsta", "stupci")
    kat, vr = list(spec["kategorije"]), [float(v) for v in spec["vrijednosti"]]
    dec, jed = int(spec.get("decimale", 1)), spec.get("jedinica", "")
    istakni = spec.get("istakni")
    w, h = float(spec.get("sirina_cm", 16)), float(spec.get("visina_cm", 6))

    def stil(vlasnik, vel, boja, bold=False):
        f = vlasnik.font; f.size = PPt(vel); f.name = FONT; f.color.rgb = PRGB.from_string(boja); f.bold = bold

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    d = CategoryChartData(number_format="0." + "0" * dec if dec else "0")
    d.categories = kat
    d.add_series(spec.get("serija", spec.get("naslov", "Vrijednost")), vr)
    tip = {"stupci": XL_CHART_TYPE.COLUMN_CLUSTERED, "vodoravni": XL_CHART_TYPE.BAR_CLUSTERED,
           "linija": XL_CHART_TYPE.LINE_MARKERS}[vrsta]
    c = s.shapes.add_chart(tip, 0, 0, PCm(w), PCm(h), d).chart
    c.has_legend = False
    c.has_title = bool(spec.get("naslov"))
    if c.has_title:
        c.chart_title.text_frame.text = spec["naslov"]
        stil(c.chart_title.text_frame.paragraphs[0], 10, P["tinta"], True)
    pl = c.plots[0]
    pl.has_data_labels = True
    ser = pl.series[0]
    if vrsta != "linija":
        pl.gap_width = 60
    else:
        ser.smooth = False
        ser.format.line.color.rgb = PRGB.from_string(P["tamna"]); ser.format.line.width = PPt(2.25)
        ser.marker.style = XL_MARKER_STYLE.CIRCLE; ser.marker.size = 8
        ser.marker.format.fill.solid(); ser.marker.format.fill.fore_color.rgb = PRGB.from_string(P["tamna"])
    polozaj = {"stupci": XL_LABEL_POSITION.OUTSIDE_END, "vodoravni": XL_LABEL_POSITION.INSIDE_END,
               "linija": XL_LABEL_POSITION.ABOVE}[vrsta]
    for i, v in enumerate(vr):
        pt = ser.points[i]
        boja_oznake = P["tinta"] if vrsta != "linija" else P["tamna"]
        if vrsta != "linija":
            boja = P["glavna"] if (istakni is None or i == istakni) else P["siva"]
            pt.format.fill.solid(); pt.format.fill.fore_color.rgb = PRGB.from_string(boja)
            if vrsta == "vodoravni" and boja == P["glavna"]:
                boja_oznake = "FFFFFF"
        # Oznaka kao TEKST u hrvatskom zapisu (kvar rad-docx 29): numFmt „0.0”
        # LibreOffice i Word s engleskim postavkama prikažu s točkom.
        dl = pt.data_label
        dl.text_frame.text = hr_broj(v, dec, jed)
        r = dl.text_frame.paragraphs[0].runs[0]
        r.font.size, r.font.bold, r.font.name = PPt(10), True, FONT
        r.font.color.rgb = PRGB.from_string(boja_oznake)
        stil(dl, 10, boja_oznake, True)
        dl.position = polozaj
    va, ca = c.value_axis, c.category_axis
    va.minimum_scale = 0
    if spec.get("max") is not None:
        va.maximum_scale = float(spec["max"])
    if vrsta == "vodoravni":
        va.visible = False; va.has_major_gridlines = False
    else:
        stil(va.tick_labels, 9, P["opis"])
        va.major_gridlines.format.line.color.rgb = PRGB.from_string(P["mreza"])
        va.format.line.fill.background()
    stil(ca.tick_labels, 10, P["tinta"])
    ca.format.line.color.rgb = PRGB.from_string(P["mreza"])

    buf = io.BytesIO(); prs.save(buf); buf.seek(0)
    z = zipfile.ZipFile(buf)
    xml = z.read("ppt/charts/chart1.xml")
    # Kvar rad-docx 28: python-pptx piše negativne axId/crossAx; shema traži nenegativne.
    xml = re.sub(rb'(<c:(?:axId|crossAx) val=")-(\d+)"', rb'\1\2"', xml)
    # bez okvira oko grafikona
    if b"<c:spPr>" not in xml.split(b"</c:chart>")[1][:200]:
        xml = xml.replace(b"</c:chart>", b'</c:chart><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>', 1)
    rels = z.read("ppt/charts/_rels/chart1.xml.rels").decode()
    cilj = re.search(r'Target="\.\./embeddings/([^"]+)"', rels).group(1)
    xlsx = z.read("ppt/embeddings/" + cilj)
    # metapodaci ugrađene tablice ne smiju nositi alat (rad-audit 35)
    xlsx = _ocisti_xlsx(xlsx)
    return {"xml": xml, "xlsx": xlsx, "cm": (w, h)}


def _ocisti_xlsx(data: bytes) -> bytes:
    zin = zipfile.ZipFile(io.BytesIO(data)); out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zin.namelist():
            b = zin.read(n)
            if n == "docProps/core.xml":
                b = re.sub(rb"(<(dc:creator|cp:lastModifiedBy|dc:description)>)[^<]*(</\2>)", rb"\1\3", b)
            zo.writestr(n, b)
    return out.getvalue()


def _crtez(rid: str, n: int, w_cm: float, h_cm: float) -> str:
    cx, cy = int(w_cm * 360000), int(h_cm * 360000)
    return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:docPr id="{7000 + n}" name="Grafikon {n}"/><wp:cNvGraphicFramePr/>'
            f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            f'<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" r:id="{rid}"/>'
            f'</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')


def ugradi_grafikone(ulaz: str, izlaz: str, specifikacije: dict, paleta: dict | None = None) -> list[str]:
    """Zamijeni svaki odlomak „[[GRAFIKON:k]]” izvornim grafikonom. Vrati popis ugrađenih ključeva."""
    P = {**PALETA, **(paleta or {})}
    with zipfile.ZipFile(ulaz) as zin:  # zatvori prije brisanja ulaza (Windows: WinError 32)
        dijelovi = {n: zin.read(n) for n in zin.namelist()}
    doc = dijelovi["word/document.xml"].decode("utf-8")
    postojeci = [int(x) for x in re.findall(r"word/charts/chart(\d+)\.xml", " ".join(dijelovi))]
    n0 = max(postojeci, default=0)
    ugradeno, novi = [], []

    def zamijeni(m):
        odl = m.group(0)
        tekst = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", odl)).strip()
        k = MJESTO.match(tekst)
        if not k:
            return odl
        kljuc = k.group(1)
        if kljuc not in specifikacije:
            raise KeyError(f"nema specifikacije za grafikon „{kljuc}”")
        n = n0 + len(novi) + 1
        rid = f"rIdKatGraf{n}"
        d = _grafikon_dijelovi(specifikacije[kljuc], P)
        novi.append((n, rid, d)); ugradeno.append(kljuc)
        ppr = re.search(r"<w:pPr>.*?</w:pPr>", odl, re.S)
        poc = re.match(r"<w:p\b[^>]*>", odl).group(0)
        return poc + (ppr.group(0) if ppr else "") + _crtez(rid, n, *d["cm"]) + "</w:p>"

    doc = re.sub(r"<w:p\b[^>]*>.*?</w:p>", zamijeni, doc, flags=re.S)
    for pref, uri in (("wp", "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"),
                      ("r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")):
        if f"xmlns:{pref}=" not in doc[:3000]:
            doc = re.sub(r"<w:document\b", f'<w:document xmlns:{pref}="{uri}"', doc, count=1)
    dijelovi["word/document.xml"] = doc.encode("utf-8")

    if novi:
        rels = dijelovi["word/_rels/document.xml.rels"].decode("utf-8")
        ct = dijelovi["[Content_Types].xml"].decode("utf-8")
        for n, rid, d in novi:
            rels = rels.replace("</Relationships>",
                                f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                                f'officeDocument/2006/relationships/chart" Target="charts/chart{n}.xml"/>'
                                "</Relationships>")
            ct = ct.replace("</Types>", f'<Override PartName="/word/charts/chart{n}.xml" ContentType='
                                        f'"application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/></Types>')
            dijelovi[f"word/charts/chart{n}.xml"] = d["xml"]
            dijelovi[f"word/embeddings/Microsoft_Excel_Worksheet{n}.xlsx"] = d["xlsx"]
            dijelovi[f"word/charts/_rels/chart{n}.xml.rels"] = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns='
                '"http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/package" '
                f'Target="../embeddings/Microsoft_Excel_Worksheet{n}.xlsx"/></Relationships>').encode()
        if 'Extension="xlsx"' not in ct:
            ct = ct.replace("</Types>", '<Default Extension="xlsx" ContentType="application/'
                                        'vnd.openxmlformats-officedocument.spreadsheetml.sheet"/></Types>')
        dijelovi["word/_rels/document.xml.rels"] = rels.encode("utf-8")
        dijelovi["[Content_Types].xml"] = ct.encode("utf-8")

    # Zadani predložak python-docx ima <w:zoom w:val="bestFit"/> bez obaveznog
    # w:percent; validator i Word to prijavljuju. Kad već prepisujemo paket, popravi.
    st = dijelovi.get("word/settings.xml")
    if st and re.search(rb"<w:zoom(?![^>]*w:percent)[^>]*/>", st):
        dijelovi["word/settings.xml"] = re.sub(rb"<w:zoom(?![^>]*w:percent)([^>]*)/>",
                                               rb'<w:zoom\1 w:percent="100"/>', st)
    with zipfile.ZipFile(izlaz, "w", zipfile.ZIP_DEFLATED) as zo:
        for n, b in dijelovi.items():
            zo.writestr(n, b)
    return ugradeno


# ------------------------------------------------------------------ CLI

def demo(izlaz: str) -> None:
    d = Document()
    d.add_paragraph("Slika 1. Business Model Canvas")
    shema_bmc(d, {"partneri": ("Ključni partneri", ["Tko nam pomaže?"]),
                  "aktivnosti": ("Ključne aktivnosti", ["Što radimo?"]),
                  "resursi": ("Ključni resursi", ["Što nam treba?"]),
                  "ponuda": ("Ponuda vrijednosti", ["Koju vrijednost nudimo?"]),
                  "odnosi": ("Odnosi s kupcima", ["Kako zadržavamo kupce?"]),
                  "kanali": ("Kanali", ["Kako dolazimo do kupaca?"]),
                  "segmenti": ("Segmenti kupaca", ["Za koga stvaramo vrijednost?"]),
                  "troskovi": ("Struktura troškova", ["Što nas košta?"]),
                  "prihodi": ("Tokovi prihoda", ["Kako zarađujemo?"])}, kurziv=True)
    d.add_paragraph("Slika 2. Postupak")
    shema_proces(d, [("Signal potražnje", "podaci o pretraživanju"), ("Mala serija", "probna izrada"),
                     ("Praćenje prodaje", "u stvarnom vremenu")],
                 [("Ponovna narudžba", "prodaje se", "poz"), ("Povlačenje", "ne prodaje se", "neg")],
                 "Povratna veza: podaci o prodaji vraćaju se u korak 1.")
    d.add_paragraph("Grafikon 1. Primjer")
    oznaka_grafikona(d, "primjer")
    tmp = izlaz + ".tmp.docx"
    d.save(tmp)
    ugradi_grafikone(tmp, izlaz, {"primjer": {"vrsta": "stupci", "kategorije": ["2023.", "2024.", "2025."],
                                              "vrijednosti": [32.1, 38.7, 41.8], "decimale": 1,
                                              "naslov": "Prihod (mlrd. USD)", "sirina_cm": 9, "visina_cm": 6}})
    import os
    os.remove(tmp)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="naredba", required=True)
    a = sp.add_parser("demo"); a.add_argument("izlaz")
    b = sp.add_parser("ugradi"); b.add_argument("rad"); b.add_argument("specifikacije")
    b.add_argument("--izlaz", required=True)
    b.add_argument("--paleta", help="JSON s bojama koje zamjenjuju zadanu paletu")
    x = ap.parse_args(argv)
    if x.naredba == "demo":
        demo(x.izlaz); print(f"✔ {x.izlaz}"); return 0
    spec = json.load(open(x.specifikacije, encoding="utf-8"))
    pal = json.load(open(x.paleta, encoding="utf-8")) if x.paleta else None
    k = ugradi_grafikone(x.rad, x.izlaz, spec, pal)
    print(f"✔ {x.izlaz}: ugrađeno {len(k)} grafikona ({', '.join(k) or 'nijedan'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
