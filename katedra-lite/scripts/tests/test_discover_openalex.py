"""Public metadata API fixtures. No network calls."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs,urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import discover_openalex as d


class Discovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.out=self.folder/'results'

    def fixture(self,titles):
        rows=[dict(id=f'src-{i}',title=t) for i,t in enumerate(titles,1)]
        rows.append(dict(id='linked',title='Existing URL',urlOrDoi='https://example.org/a'))
        d.save(self.folder/'paper.json',dict(sources=rows))

    def test_batch_uses_title_only_and_bounds_terms(self):
        q=d.normalize('“Riječi” & \n društvo: Uvod | Zagreb, 2017.')
        self.assertEqual('riječi društvo uvod zagreb 2017',q)
        terms=[q+str(i) for i in range(26)]
        for provider,key in (('openalex','filter'),('openaire','mainTitle')):
            batches=list(d.batches(terms,provider))
            self.assertEqual(26,sum(map(len,batches)))
            query=parse_qs(urlsplit(d.endpoint(provider,batches[0])).query)[key][0]
            self.assertIn('" OR "',query)
            if provider=='openalex':
                self.assertTrue(query.startswith('title.search:'))
            else:
                self.assertEqual(4,query.count(' OR '))

    @patch.object(d,'fetch')
    def test_cache_duplicate_source_ids_and_top_five(self,fetch):
        self.fixture(['Title one','title one','Other work',''])
        fetch.return_value={'meta':{'count':8},'results':[
            {'title':'Title one','authorships':[{'author':{'display_name':name}}
                        for name in ['Ana Horvat','Dino Bilić']],
             'publication_year':2021,'id':f'https://openalex.org/W{i}',
             'doi':f'https://doi.org/10.1234/abc.{i}'} for i in range(8)]}
        for _ in range(2):
            self.assertEqual(10,d.discover(self.folder,self.out,'openalex'))
        fetch.assert_called_once()
        data=json.loads((self.out/'openalex.json').read_text(encoding="utf-8"))
        self.assertEqual({'src-1','src-2'},{r['id'] for r in data})
        first=data[0]
        self.assertEqual('paper.json',first['work'])
        self.assertEqual('10.1234/abc.0',first['doi'])
        self.assertEqual('2021',first['year'])
        self.assertEqual('Ana Horvat; Dino Bilić',first['authors'])
        log=json.loads((self.out/'openalex-log.json').read_text(encoding="utf-8"))
        self.assertEqual(3,log['eligible'])
        self.assertEqual(1,len(log['missingTitleOrOversize']))
        self.assertEqual('cached',log['attempts'][0]['status'])

    @patch.object(d,'fetch')
    def test_429_cooldown_persists_without_caching_miss(self,fetch):
        self.fixture([f'Članak {i}' for i in range(10)])
        fetch.side_effect=HTTPError('url',429,'budget',{'Retry-After':'1954'},None)
        before=d.time.time()
        for _ in range(2):
            self.assertEqual(0,d.discover(self.folder,self.out,'openaire'))
        fetch.assert_called_once()
        log=json.loads((self.out/'openaire-log.json').read_text(encoding="utf-8"))
        self.assertGreaterEqual(log['limits']['retryAt'],before+1954)
        self.assertEqual(['deferred','deferred'],[r['status'] for r in log['attempts']])

    def test_graph_combines_names_without_guessing_doi_or_year(self):
        item={'id':'some::id','mainTitle':'Naslov','authors':[{'name':'Ana','surname':'Anić'},
              {'fullName':'Institut'}],'pids':[{'scheme':'isbn','value':'123'}]}
        result=d.candidate('openaire',item,'now')
        self.assertEqual('Ana Anić; Institut',result['authors'])
        self.assertIn('articleId=some::id',result['url'])
        self.assertEqual(('', ''),(result['doi'],result['year']))
        item.update(publicationDate='2012-01-01',pids=[{'scheme':'doi','value':'10.1234/test'}])
        self.assertEqual('https://doi.org/10.1234/test',d.candidate('openaire',item,'now')['url'])

    @patch.object(d,'fetch')
    def test_graph_hourly_request_limit_survives_restart(self,fetch):
        self.fixture(['Title'])
        cache=self.out/'openaire-cache'
        cache.mkdir(parents=True)
        d.save(cache/'limits.json',dict(requests=[d.time.time()-123]*55))
        self.assertEqual(0,d.discover(self.folder,self.out,'openaire'))
        fetch.assert_not_called()
        log=json.loads((self.out/'openaire-log.json').read_text(encoding="utf-8"))
        self.assertEqual('deferred',log['attempts'][0]['status'])
        self.assertGreater(log['limits']['retryAt'],d.time.time()+3400)
