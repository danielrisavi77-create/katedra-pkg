"""Small synthetic fixtures for PDF layout, bibliography and CLI coverage."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import fpzg_manuscript as fp


PAPER = """O javnom
sudjelovanju

Horvat, Ana

Master's thesis / Diplomski rad
2025
Trajna poveznica: https://example.org/front
\fSadržaj
1. Uvod ........ 1
4. Zaključak …… 5
5. Literatura ...... 6
\f1.Uvod

Uvodna rečenica (Horvat, 2022).

2. Teorija
Izvorna formula.

3. Empirijska analiza
Prvi nalaz.

4. Zaključak
Značenje nalaza.
5. Popis literature
1. Horvat, Ana (2022a) Prvi naslov. Časopis 1.
https://example.org/duga-
putanja/ (pristupljeno 1.1.2025.)
2. Radić, I. i Matić, M.
(2021). Drugi naslov? Društvo. DOI: 10.1234/
abc.102
3. Nije naveden autor ni godina.
4. Institut (2023) Izvješće o
  5
\fjavnosti. Zagreb.
7. Prilozi
1. Lažni navod (2000) isključen.
Sažetak
Kratka inačica.
Ključne riječi: rad, kultura
Abstract
English version.
Keywords: research
"""


class TestImport(unittest.TestCase):
    def test_extract_keeps_unresolved_items_and_excludes_appendix(self):
        doc,stats=fp.extract(PAPER)
        self.assertEqual('O javnom sudjelovanju',doc['title'])
        self.assertEqual(4,stats['sources'])
        self.assertEqual(3,stats['parsed'])
        self.assertEqual(2,stats['identifiers'])
        self.assertEqual(1,stats['dois'])
        a,b,c,d=doc['sources']
        self.assertEqual(('Horvat, Ana','2022a','Prvi naslov'),(a['authors'],a['year'],a['title']))
        self.assertEqual('https://example.org/duga-putanja/',a['urlOrDoi'])
        self.assertEqual('Drugi naslov?',b['title'])
        self.assertEqual('https://doi.org/10.1234/abc.102',b['urlOrDoi'])
        self.assertEqual('',c['year'])
        self.assertEqual('Izvješće o javnosti',d['title'])
        self.assertIn('src-3',stats['missing'])
        sections={s['role']:s['text'] for s in doc['sections']}
        self.assertIn('Nije naveden',sections['literatura'])
        self.assertNotIn('Lažni',sections['literatura'])
        self.assertIn('Prvi nalaz',sections['analiza'])
        self.assertEqual('rad, kultura',sections['kljucne_rijeci'])
        self.assertIn('Keywords:',sections['summary'])
        self.assertNotIn('example.org/front',json.dumps(doc))

    def test_caps_headings_and_dense_bibliography(self):
        doc,stats=fp.extract('UVOD\nTekst.\nZAKLJUČAK\nKraj.\nSAŽETAK\nKratko.\n'
                             'LITERATURA\nHorvat, B. (2017) Načela. 1-3.Kos, A. (2018) Pojmovi.\n'
                             'Novak, J. (2019) Pregled.\n')
        self.assertEqual(['2017','2018','2019'],[s['year'] for s in doc['sources']])
        self.assertIn('empty_summary',stats['warnings'])
        self.assertEqual('Kratko.',doc['sections'][5]['text'])

    def test_no_ocr_guess(self):
        with self.assertRaises(ValueError):
            fp.extract('\f   \f')

    def test_cli_writes_metrics_to_sibling(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/'pdf'
            src.mkdir()
            (src/'test.PDF').touch()
            out=Path(tmp)/'data'
            result=subprocess.CompletedProcess([],0,stdout=PAPER.encode())
            with patch.object(sys,'argv',['import',str(src),str(out)]),patch.object(
                    subprocess,'run',return_value=result) as invoke:
                self.assertEqual(0,fp.main())
            self.assertEqual('pdftotext',invoke.call_args.args[0][0])
            self.assertEqual(['test.json'],[p.name for p in out.iterdir()])
            self.assertEqual(4,json.loads((out.parent/'data-stats.json').read_text(encoding="utf-8"))['test.PDF']['sources'])

    def test_plain_contents_and_appendix_intro(self):
        doc,stats=fp.extract("Sadržaj\n1. UVOD\n8. ZAKLJUČAK\n9. LITERATURA\f"
                             "1. Uvod\nPravi tekst.\n2. Okvir\nRazrada.\n3. Analiza\nNalazi.\n"
                             "8. Zaključak\nKraj.\n9. Literatura\nNovak (2023) Naslov."
                             "\fDodatak: Razgovor\nUvodne napomene:\nUpute.")
        self.assertIn('skipped_contents',stats['warnings'])
        self.assertEqual('Pravi tekst.',doc['sections'][0]['text'])
        self.assertEqual('Kraj.',doc['sections'][3]['text'])
        self.assertEqual('Naslov',doc['sources'][0]['title'])

    def test_bibliography_formats_and_urls(self):
        doc,stats=fp.extract("Uvod\nTekst.\nLiteratura\nA) KNJIGE I ZNANSTVENI ČLANCI:\n"
                             "1. Horvat, Ana. „Pravo i grad“, Časopis, 2014.\n"
                             "2. Matić, Ivan. Knjiga. Zagreb: Naklada, 2008.\n"
                             "B) INTERNET:\nhttps://example.org/a,pristupljeno 1.1.2025.\n"
                             "https://example.org/b (pristupljeno 4.2.2025.)")
        self.assertEqual(4,stats['sources'])
        a,b,c,d=doc['sources']
        self.assertEqual(('Horvat, Ana','2014','Pravo i grad'),(a['authors'],a['year'],a['title']))
        self.assertEqual('Knjiga',b['title'])
        self.assertEqual('https://example.org/a',c['urlOrDoi'])
        self.assertEqual('',d['year'])

    def test_numbered_website_with_attribution(self):
        doc,_=fp.extract("Uvod\nTekst.\nLiteratura\n1. Web.hr Naslovhttps://example.org/put-\n"
                         "anja/ Agencija (2003). Pristupljeno 09.03.2024.\n2. https://example.org/b")
        a,b=doc['sources']
        self.assertEqual(('Agencija','2003','Naslov'),(a['authors'],a['year'],a['title']))
        self.assertEqual('https://example.org/put-anja/',a['urlOrDoi'])
        self.assertEqual('',b['year'])

    def test_unnumbered_chapters_and_name_colon_books(self):
        doc,_=fp.extract("Osnove ...... 2\nDizajn istraživanja ..... 5\fUvod\nTekst.\n"
                         "Osnove\nPojmovi.\nDizajn istraživanja\nMetoda.\nLiteratura\n"
                         "Ana Horvat: Naslov, Izdavač, 2013.\nIvan Matić: Tekst, Tisak, 2014.")
        self.assertIn('Metoda.',doc['sections'][2]['text'])
        self.assertEqual(['Ana Horvat','Ivan Matić'],[s['authors'] for s in doc['sources']])

    def test_tight_numbering_date_and_captioned_appendix(self):
        doc,stats=fp.extract("Uvod\nTekst.\nLiteratura\n1.Anić, I. (2022) Prvi.\n"
                             "2. Babić, N. (2023) Drugi.\n3.Čolić, I. (2017) Treći.\n"
                             "10.Đurđić, A. (9.08.2024.) Vijest.\n"
                             "Prilog 1. Građa za kodiranje\n1. Intervju (2017) Zapis.")
        self.assertEqual(4,stats['parsed'])
        self.assertEqual('2024',doc['sources'][-1]['year'])
        self.assertEqual('Anić, I.',doc['sources'][0]['authors'])
        self.assertEqual('Đurđić, A.',doc['sources'][-1]['authors'])
        self.assertNotIn('Intervju',doc['sections'][4]['text'])

    def test_wrapped_access_dates_do_not_disable_unnumbered_splitting(self):
        doc,stats=fp.extract("Uvod\nTekst.\nLiteratura\nHorvat (2018) Prvo. Pristupljeno\n"
                             "18. kolovoza 2021. https://example.org/a\n"
                             "actu.fr (2021) Drugo. https://example.org/b Pristupljeno\n"
                             "1. Srpnja 2022.\nAgencija (2022) Treće.")
        self.assertEqual(3,stats['sources'])
        self.assertEqual(3,stats['parsed'])
        self.assertEqual('https://example.org/a',doc['sources'][0]['urlOrDoi'])


def test_chicago_title_continuation_and_fused_byline():
    lines=['Ming-Yen Tsai: From Adversaries to Partners? Chinese and Russian Military Cooperation after',
           '', 'the Cold War, Greenwood Publishing Group, Inc., Westport, Connecticut, 2003.',
           '', 'TimoKivimäki: War Or Peace in the South China Sea, NIAS press, Kopenhagen , 2002.']
    entries=fp.split_entries(lines)
    assert len(entries)==2
    assert fp.parse_entry(entries[0],1)['title'].endswith('after the Cold War')
    assert fp.parse_entry(entries[1],2)['authors']=='Timo Kivimäki'
    assert len(fp.split_entries(['Ana Horvat: Uvod, Zagreb, 2019.', '', 'drugi dio, Zagreb, 2021.']))==2
