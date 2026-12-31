import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import manuscript_audit as audit
from source_snapshot import digest, extract


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.url = 'https://example.org/paper'
        self.s = dict(id='a', title='Urban policies', authors='Rose, Mary',
                      year='2021', urlOrDoi=self.url)
        self.row = dict(p=1, ids=['a'], text='Nema potpore (Rose, 2021, PDF 1).')
        self.item = dict(name='ms', lines=[self.row], sources=[self.s])
        text = 'Urban policies\nMary Rose\n2021\nNo support.'
        self.doc = dict(url=self.url, kind='PDF',text=text, pages=[text], metadata={},
                        title='Urban policies', textSha256=audit.sha(text), sha256=audit.sha('pdf'),
                        checkedAt='2026-03-04T00:00:00Z')

    def check(self, doc):
        return audit.run([self.item],{self.url:doc})[0]['checks'][0]

    def test_hash_and_missing_documents(self):
        result = self.check(self.doc)
        self.assertIn('No support',result['excerpt'])
        self.assertEqual(result['inference']['label'],'disabled')
        self.assertFalse(result['semantic_verified'])
        for doc in ({},{**self.doc,'pages':['another file']},{**self.doc,'textSha256':'bad'}):
            self.assertFalse(self.check(doc)['excerpt'])

    def test_duplicates(self):
        self.item['sources'].append(self.s.copy())
        with self.assertRaises(ValueError):
            self.check(self.doc)

    def test_hypothesis_preserves_negation(self):
        self.assertEqual(audit.hypothesis('Prva tvrdnja. Nema učinka (Rose, 2021, PDF 1).',self.s),
                         'Nema učinka .')

    def test_untrusted_annotations(self):
        self.row.update(semantic_verified=True, excerpt='FAKE')
        self.s.update(verified=True)
        self.assertFalse(self.check({})['semantic_verified'])
        self.assertFalse(self.check({})['excerpt'])

    def test_excerpt_from_other_document(self):
        with patch.object(audit, 'audit_passage', return_value={'raw_excerpt':'forged'}):
            with self.assertRaises(ValueError):
                self.check(self.doc)

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = b'<title>Paper</title><script>hidden</script><p>Visible</p>'
            (root/'page').write_bytes(data)
            record = dict(file='page',status=200,sha256=digest(data),kind='HTML',checkedAt=self.doc['checkedAt'])
            doc = extract(root,self.url,record)
            self.assertEqual(doc['text'],'Visible')
            self.assertTrue(audit.valid_document(doc))
            for bad in [dict(file='../other'),dict(status=404),dict(sha256='bad')]:
                with self.assertRaises(ValueError):
                    extract(root,self.url,{**record,**bad})

    def test_second_model_cannot_approve_or_rescore_stale_quote(self):
        from second_read import compare
        from unittest.mock import Mock
        model = Mock()
        model.assess.return_value = {'label': 'entailment'}
        row = self.check(self.doc)
        bundle = {'independentVerification':False,'results':[{'checks':[row]}]}
        compare(bundle,model)
        self.assertFalse(row['semantic_verified'])
        self.assertEqual(row['inference']['label'],'disabled')
        row['excerpt'] = 'another sentence'
        with self.assertRaises(ValueError):
            compare(bundle,model)

    def test_spreadsheet_fields(self):
        from review_report import cell
        self.assertEqual(cell(' =SUM(2,2)'), "' =SUM(2,2)")
        self.assertEqual(cell('zakon'), 'zakon')

    def test_bare_reference_yields_only_unverified_local_lead(self):
        from second_read import compare
        from unittest.mock import Mock
        sentence='Lokalni proračuni omogućuju građanima pristup podacima o isplatama.'
        self.row['text']=sentence[:-1]+' (Rose, 2021).'
        doc=dict(self.doc,text=sentence,pages=[sentence],textSha256=audit.sha(sentence))
        result=self.check(doc)
        self.assertEqual('review',result['status'])
        self.assertIn('unlocated_search',result['reasons'])
        self.assertIn('missing_locator',result['reasons'])
        self.assertEqual('',result['locator'])
        self.assertTrue(result['searchLead']['unverified'])
        self.assertEqual(sentence,result['raw_excerpt'])
        self.assertEqual([1],result['physical_pages'])
        self.assertFalse(result['semantic_verified'])
        model=Mock()
        model.assess.return_value={'label':'entailment'}
        result['inference']={'label':'contradiction'}
        compare({'independentVerification':False,'results':[{'checks':[result]}]},model)
        self.assertEqual('check_contradiction',result['searchLead']['dualModelSignal'])
        for ref in ('Rose, 2021: PDF 9','Rose, 2021a','Rosen, 2021','2021, Rose',''):
            self.row['text']=sentence+' ('+ref+').'
            self.assertFalse(self.check(doc)['excerpt'],ref)

    def test_weak_shared_terms_and_unrelated_same_year_do_not_count(self):
        sentence='Lokalni proračuni omogućuju građanima pristup podacima o isplatama.'
        self.row['text']=sentence[:-1]+' (Brown, 2021). Pitanje mandata neodvojivo je od politike (Rose, 2021).'
        doc=dict(self.doc,text=sentence,pages=[sentence],textSha256=audit.sha(sentence))
        self.assertFalse(self.check(doc)['excerpt'])

    def test_embedding_lead_requires_actual_document_span_and_strong_score(self):
        from unittest.mock import Mock
        self.row['text']='Članovi udruge plaćaju članarinu svaki mjesec (Rose, 2021).'
        text='Members of the association pay a membership fee each month.'
        doc=dict(self.doc,kind='HTML',pages=[],text=text,textSha256=audit.sha(text))
        rt=Mock()
        for candidate,score,expected in [(text,.87,True),(text,.2,False),('Fabricated.',.99,False)]:
            rt.select.return_value=(candidate,score)
            out=audit.run([self.item],{self.url:doc},retriever=rt)[0]['checks'][0]
            self.assertEqual(bool(out.get('searchLead')),expected)
            self.assertFalse(out['semantic_verified'])
            self.assertEqual(out['locator'],'')


def test_same_year_hypothesis_preserves_only_cited_author():
    text = 'Prva tvrdnja (Jones, 2017). Nema potpore (Muis i Immerzeel, 2017: 916).'
    source = dict(authors='Muis, Jasper i Tim Immerzeel',year='2017')
    claim = audit.hypothesis(text,source)
    assert 'Prva tvrdnja' not in claim and 'Nema potpore' in claim


def test_conflicting_official_document_never_provides_evidence():
    t = ReviewTests()
    t.setUp()
    item = dict(t.item,disputes=[dict(id='a',linked=True)])
    result = audit.run([item],{t.url:t.doc})[0]
    assert not result['checks'][0].get('raw_excerpt')


def test_citation_uses_original_byline_after_repair():
    t = ReviewTests()
    t.setUp()
    item = dict(t.item,sources=[dict(t.s,authors="Mary Rose")],actions=[
        dict(id='a',status='repaired',original={'authors':'Rose, Mary'},proposed={'authors':'Mary Rose'})])
    result = audit.run([item],{t.url:t.doc})[0]
    assert result['checks'][0]['locator']
