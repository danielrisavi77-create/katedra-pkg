"""SRU diagnostics, record extraction and independent, network-free cache replay."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import discover_nsk as nsk


MARC = """<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
<numberOfRecords>1</numberOfRecords><records><record><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim">
<controlfield tag="001">990000000000109367</controlfield>
<controlfield tag="008">010101s2022    ci</controlfield>
<datafield tag="100"><subfield code="a">Novak, Ana</subfield></datafield>
<datafield tag="700"><subfield code="a">Horvat, Ivan</subfield><subfield code="4">aut</subfield></datafield>
<datafield tag="700"><subfield code="a">Urednik, Marko</subfield><subfield code="4">edt</subfield></datafield>
<datafield tag="245"><subfield code="a">Istraživanje lokalne uprave :</subfield>
<subfield code="b">pravila sudjelovanja /</subfield><subfield code="c">Ana Novak, Ivan Horvat.</subfield></datafield>
<datafield tag="264" ind2="1"><subfield code="b">Naklada,</subfield><subfield code="c">2022.</subfield></datafield>
<datafield tag="020"><subfield code="a">978-0-306-40615-7</subfield></datafield>
<datafield tag="856"><subfield code="u">https://example.org/untrusted</subfield></datafield>
</record></recordData></record></records></searchRetrieveResponse>""".encode()


class TestNsk(unittest.TestCase):
    def setUp(self):
        self.row=dict(work='a.json',id='src-2',oldId='src-5',original=dict(
            title='Istraživanje lokalne uprave',authors='Novak, Ana i Horvat, Ivan',
            year='2022',venue='Zagreb: Naklada.'))

    def test_extract_real_fields_and_preserve_original_author_order(self):
        count,[item]=nsk.parse(MARC)
        self.assertEqual(count,1)
        self.assertEqual(item['title'],'Istraživanje lokalne uprave: pravila sudjelovanja')
        self.assertEqual(item['authors'],'Novak, Ana; Horvat, Ivan')
        self.assertEqual(item['year'],'2022')
        self.assertEqual(item['isbn'],'9780306406157')
        self.assertFalse(nsk.isbn_ok('9780306406158'))
        self.assertEqual(item['url'],nsk.record_url(item['recordId']))
        self.assertNotIn('example.org',item['url'])

    def test_conflicting_dates_do_not_become_a_certified_edition(self):
        _,[item]=nsk.parse(MARC.replace(b's2022',b's2021'))
        self.assertEqual(item['year'],'')
        self.assertEqual(item['years'],['2021','2022'])

    def test_invalid_queries_and_unsafe_xml(self):
        for bad in (b'<!DOCTYPE x>'+MARC, b'<invalid/>',
                    MARC.replace(b'<records>',b'<diagnostics/><records>')):
            with self.assertRaises(ValueError):
                nsk.parse(bad)
        with self.assertRaises(ValueError):
            nsk.record_url('99&query=other')

    @patch.object(nsk,'build_opener')
    def test_replay_integrity_and_offline(self,opener):
        rows=[self.row]
        url,_=next(nsk.groups(rows))
        with tempfile.TemporaryDirectory() as folder:
            cache=Path(folder)
            file=cache/(nsk.sha(url.encode())+'.xml')
            file.write_bytes(MARC)
            info={url:dict(file=file.name,sha256=nsk.sha(MARC),status=200,checkedAt='2026-01-01T10:00:00Z')}
            (cache/'requests.json').write_text(json.dumps(info), encoding="utf-8")
            verified=nsk.collect(rows,cache,offline=True)
            [item],_=nsk.replay(rows,cache,verified)
            self.assertEqual(item['original'],self.row['original'])
            self.assertEqual(item['oldId'],'src-5')
            file.write_bytes(MARC+b' ')
            data,[attempt]=nsk.replay(rows,cache,verified)
            self.assertEqual(data,[])
            self.assertEqual(attempt['status'],'stale')
        opener.assert_not_called()

    def test_grouped_search_never_includes_private_identifiers_or_raw_cql(self):
        row={**self.row,'original':{**self.row['original'],'title':'Pravila " OR host=example.org'}}
        [(url,_)]=nsk.groups([row])
        self.assertTrue(url.startswith(nsk.BASE+'?'))
        self.assertNotIn('src-2',url)
        self.assertNotIn('a.json',url)
        self.assertNotIn('host%3D',url)
        retry=list(nsk.fallback([self.row],[{'queryUrl':next(nsk.groups([self.row]))[0],
                                            'status':'diagnostic'}]))
        self.assertNotIn('alma.creator',retry[0][0])


def test_union_link_is_only_a_title_query():
    from discover_nsk import union_search
    from urllib.parse import urlsplit, parse_qs
    link=urlsplit(union_search('Odgovornost & demokracija, 2021?'))
    assert link.netloc=='katalog.bukinet.hr'
    assert parse_qs(link.query)=={'vid':['385BUKINET_NETWORK:VU1_UNION'],'query':['title,contains,Odgovornost demokracija 2021']}
    assert union_search('') is None
