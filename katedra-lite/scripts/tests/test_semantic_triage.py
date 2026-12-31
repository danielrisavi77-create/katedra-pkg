import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import semantic_triage as t
from train_triage import samples


class TestScreen(unittest.TestCase):
    def setUp(self):
        self.text = 'Volonteri pomažu u školi.'
        self.model = dict(version=1, **{k:dict(intercept=-3,weights={}) for k in ('concern','interpretation')})
        self.row = dict(p=1,id='a',excerpt=self.text,raw_excerpt=self.text,excerptHash=t.digest(self.text),
                        paragraphHash=t.digest(self.text),claim=self.text,reasons=[],retrievalScore=.92,
                        inference={'scores':{'entailment':.99}})

    def test_strong_signal_is_never_an_approval(self):
        result=t.classify(self.text,self.row,self.model)
        self.assertEqual('support_candidate',result['label'])
        self.assertFalse(result['semantic_verified'])
        for changed in [dict(excerpt='fake'),dict(paragraphHash='bad'),dict(excerptHash='bad'),
                        dict(reasons=['unlocated_search']), dict(reasons=['printed_page_not_found']),dict(reasons=['garbled_text'])]:
            self.assertEqual('priority_review',t.classify(self.text,{**self.row,**changed},self.model)['label'])

    def test_no_claim_certification_from_similarity(self):
        self.row.update(inference={},claim='Drugi grad.',retrievalScore=.99)
        self.assertEqual('context_review',t.classify(self.text,self.row,self.model)['label'])

    def test_unrelated_label_and_in_sample_fallback_rejected(self):
        item=dict(name='a',checks=[self.row],queue=[{'p':1,'claim':{'text':self.text}}])
        label=dict(name='a',p=1,id='a',label='supported',paragraphHash=t.digest('an earlier draft'))
        with self.assertRaises(ValueError):
            list(samples({'results':[item]},[label]))
        with self.assertRaises(ValueError):
            t.apply_profile(item,[],{'trainingWorks':['a'],'heldOut':{'a':{'trainingWorks':['a']}}})

    def test_supplied_profile_excludes_each_work(self):
        path=Path(__file__).resolve().parents[2]/'evals/semantic/fpzg-pilot-v1.json'
        profile=json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(6,len(profile['heldOut']))
        for name,fold in profile['heldOut'].items():
            self.assertEqual(set(profile['trainingWorks'])-{name},set(fold['trainingWorks']))
            self.assertFalse(t.classify(self.text,self.row,fold)['semantic_verified'])

    def test_uncited_list_inside_an_interpretation(self):
        self.model['interpretation']['intercept']=4
        text='Smatram da je to važno. Mjera obuhvaća gradove, općine, županije i državu.'
        result=t.classify(text,None,self.model)
        self.assertEqual('uncited_review',result['label'])
        self.assertIn('check_list_scope',result['flags'])
        separate='Mjera obuhvaća samo gradove. U radu opisujem uzroke, posljedice, rizike i troškove.'
        self.assertEqual('interpretation_candidate',t.classify(separate,None,self.model)['label'])


class TestPairedRank(unittest.TestCase):
    def setUp(self):
        self.text = 'Volonteri pomažu u školi.'
        excerpt = 'Volunteers help at school.'
        self.model = dict(version=1,concern=dict(intercept=-3,weights={}),
                          interpretation=dict(intercept=-3,weights={}),
                          support=dict(intercept=2,weights={}))
        self.row = dict(p=1,id='a',excerpt=excerpt,raw_excerpt=excerpt,excerptHash=t.digest(excerpt),
                        paragraphHash=t.digest(self.text),claim=self.text,reasons=['no_lexical_overlap'],
                        retrievalScore=.87,locator='str. 12',
                        inference={'scores':{'entailment':.1,'contradiction':.01,'neutral':.89}},
                        secondInference={'scores':{'entailment':.2,'contradiction':.01,'neutral':.79}})

    def test_complementary_signal_and_v1_fallback(self):
        result=t.classify(self.text,self.row,self.model)
        self.assertEqual('paired_rank', result['supportBasis'])
        self.assertEqual('support_candidate', result['label'])
        self.assertFalse(result['semantic_verified'])
        del self.model['support']
        self.assertEqual('context_review', t.classify(self.text,self.row,self.model)['label'])

    def test_ranking_does_not_override_warning(self):
        for changed in [dict(reasons=[reason]) for reason in (
                'multiple_citations','frequency_claim','garbled_text','possible_negation_mismatch',
                'article_not_found','numbers_not_found','strong_inference','universal_claim')] + [
                dict(locator=''), dict(paragraphHash='bad'), dict(excerptHash='bad'),
                dict(raw_excerpt=''), dict(secondInference={}), dict(claim='Pomažu 34 sata.'),
                dict(inference={'scores':{'entailment':.4,'contradiction':.15,'neutral':.45}})]:
            out=t.classify(self.text,self.row | changed,self.model)
            self.assertNotEqual('support_candidate',out['label'],changed)
            self.assertFalse(out['semantic_verified'])

    def test_only_article_references_may_be_resolved_from_locator(self):
        self.assertTrue(t._article_numbers_only(dict(claim='Članak 21.',locator='čl. 20–21')))
        for claim in ('Članak 21 spominje 21 osobu.', 'Članak 20a', 'Uvjet je 21 godina.',
                      'Članak 20,5', 'Članak 19'):
            self.assertFalse(t._article_numbers_only(dict(claim=claim,locator='čl. 20–21')))
        self.assertTrue(t._matching_quantity(dict(claim='pet godina',excerpt='five years')))
        self.assertFalse(t._matching_quantity(dict(claim='pet godina',excerpt='four years')))

    def test_overlap_cannot_override_contradiction(self):
        row=self.row | dict(claim=self.row['excerpt'],
                            secondInference={'scores':dict(entailment=.1,neutral=.2,contradiction=.7)})
        self.assertEqual('context_review', t.classify(self.text,row,self.model)['label'])

    def test_fit_rejects_modified_extract(self):
        row=self.row | dict(raw_excerpt='Modified')
        work=dict(name='a',checks=[row],queue=[dict(p=1,claim=dict(text=self.text))])
        example=dict(name='a',p=1,id='a',label='supported',paragraphHash=t.digest(self.text))
        with self.assertRaisesRegex(ValueError,'stale extract'):
            list(samples({'results':[work]},[example]))
