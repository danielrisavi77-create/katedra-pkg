import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import tempfile
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crossref_snapshot as registry
from scholarly_edition import scholarly_edition


class EditionTests(unittest.TestCase):
    def test_instrument_date(self):
        title = "Convention on Public Participation"
        url = "https://www.ohchr.org/en/instruments-mechanisms/instruments/test"
        text = f"Welcome to the United Nations {title} ADOPTED 12 May 1971 BY General Assembly resolution 21 Entry into force 1978."
        doc = dict(
            text=text,
            title=title + " | OHCHR",
            url=url,
            textSha256=hashlib.sha256(text.encode()).hexdigest(),
            metadata={},
        )
        source = dict(authors="Ujedinjeni narodi", title=title, year="1971")
        self.assertTrue(scholarly_edition(source, doc))
        for change in (
            dict(year="1978"),
            dict(authors="Netko"),
            dict(title="Convention"),
        ):
            self.assertFalse(scholarly_edition({**source, **change}, doc))

    def test_cover(self):
        url = "https://urn.nsk.hr/urn:nbn:hr:114:123"
        text = f"Razvoj općina Marić, Ana Master's thesis / Diplomski rad (sveučilišni) 2022 Degree Grantor / Ustanova Permanent link / Trajna poveznica: {url} Download date 2026\fAna Marić\nRAZVOJ OPĆINA"
        doc = dict(
            text=text,
            url=url,
            textSha256=hashlib.sha256(text.encode()).hexdigest(),
            kind="PDF",
        )
        s = dict(authors="Ana Marić", title="Razvoj općina", year="2022")
        self.assertTrue(scholarly_edition(s, doc))
        self.assertFalse(scholarly_edition(dict(s, year="2026"), doc))
        self.assertFalse(scholarly_edition(s, dict(doc, url=url + "1")))

    def test_public_search_is_optional_and_unambiguous(self):
        s = dict(
            title="Regional institutions in transition", year="2021", authors="Ann Doe"
        )
        m = dict(
            title=[s["title"]],
            issued={"date-parts": [[2021]]},
            author=[dict(given="Ann", family="Doe")],
            DOI="10.1234/abc",
        )
        self.assertTrue(registry.exact(s, m))
        self.assertFalse(registry.exact(s, dict(m, subtitle=["New edition"])))
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(registry, "read") as fetch,
        ):
            p = Path(d)
            (p / "a.json").write_text(
                json.dumps(dict(sources=[s], sections=[dict(text="private")]))
            , encoding="utf-8")
            registry.collect(p, p / "out")
            fetch.assert_not_called()
            fetch.return_value = {"items": [m, dict(m, DOI="10.1234/def")]}
            registry.collect(p, p / "out", True)
            self.assertNotIn("private", fetch.call_args.args[0])
            self.assertNotIn(
                "doi", registry.load(p / "out/linked/a.json")["sources"][0]
            )


class DocumentRouting(unittest.TestCase):
    def test_allowed_routes(self):
        import hrcak_documents as h

        self.assertEqual(
            h.trusted("http://hrcak.srce.hr/123"), "https://hrcak.srce.hr/123"
        )
        for address in [
            "https://hrcak.srce.hr.evil.invalid/123",
            "https://hrcak.srce.hr/../123",
            "https://hrcak.srce.hr/123?next=abc",
            "http://localhost/123",
        ]:
            self.assertIsNone(h.trusted(address))
        self.assertIsNone(
            h.single_pdf(b'<a href="/file/123">PDF</a><a href="/file/456">PDF</a>')
        )
        with self.assertRaises(ValueError):
            registry.read("https://api.crossref.org.evil.invalid/works/123")

    def test_retrieval_excludes_abstract_and_references(self):
        from retrieval_benchmark import windows

        data = {
            "sections": [
                {"role": k, "text": (k + " ") * 300}
                for k in ["literatura", "uvod", "sazetak"]
            ]
        }
        sampled = windows(data)
        self.assertEqual(len(sampled), 10)
        self.assertEqual(set(" ".join(sampled).split()), {"uvod"})


class LayoutSignals(unittest.TestCase):
    def test_running_headers_and_interleaved_columns(self):
        from semantic_triage import _layout_flags
        self.assertIn('journal_header',_layout_flags('Pravo, godina 8. (2012), broj 1, str. 212–233'))
        self.assertIn('possible_mixed_columns',_layout_flags('Tekst.    Another\nstupac   column'))
        self.assertEqual([], _layout_flags('    Uvučen redak\n    i nastavak.'))

    def test_word_sequence_and_line_breaks(self):
        from semantic_triage import _quote_words
        self.assertEqual(_quote_words('Ovo je re-\n   dak.'),_quote_words('Ovo je redak.'))
        self.assertNotEqual(_quote_words('Nije 20.'),_quote_words('Nije 21.'))


class RepositoryDuplicates(unittest.TestCase):
    def test_compare_underlying_text(self):
        from fpzg_manuscript import body_digest
        a = 'Trajna poveznica 1\fAutor\nSadržaj'
        b = 'Trajna poveznica 2\fAutor Sadržaj'
        self.assertEqual(body_digest(a),body_digest(b))
        self.assertNotEqual(body_digest(a), body_digest(b+' izmjena'))
        with self.assertRaises(ValueError):
            body_digest('Trajna poveznica 1\f ')

    def test_generic_metadata_cannot_override_a_mismatched_thesis(self):
        from document_identity import check_identity
        url='https://urn.nsk.hr/urn:nbn:hr:114:123'
        text="Razvoj općina\n\nMarić, Ana\n\nMaster's thesis / Diplomski rad (sveučilišni)\n2022\nDegree Grantor / Ustanova\nPermanent link / Trajna poveznica: "+url+'\fAna Horvat\nNOVI GRADOVI'
        source=dict(title='Razvoj općina',authors='Marić, Ana',year='2022',urlOrDoi=url)
        doc=dict(text=text,kind='PDF',metadata={},url=url,sha256='a'*64,checkedAt='2026-01-01T00:00:00Z',
                 textSha256=hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual('needs_review',check_identity(source,doc)['status'])
