#!/usr/bin/env python3
"""Public catalogue discovery only. No matches or verification decisions.

python discover_openalex.py manuscripts output --provider openaire
python discover_openalex.py manuscripts output --provider openalex

Queries disclose source titles to the chosen public catalogue. Only the first
page per batch is retrieved. Misses, especially on broad titles, do not imply
absence. Use a single process per provider and cache directory.
"""
import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, HTTPRedirectHandler, build_opener


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding='utf8')
    tmp.replace(path)


def normalize(title):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFC', title).lower()))


def batches(queries, provider):
    # Group similarly long titles so short queries don't displace long ones.
    batch = []
    order = sorted(queries, key=lambda x:(len(x), x))
    if provider == "openaire":
        order.sort(key=lambda x: abs(len(x)-64))
    for query in order:
        size = len(' OR '.join(f'"{s}"' for s in batch+[query]).encode())
        if batch and (len(batch)>=(5 if provider=="openaire" else 24) or size>(1450 if provider=='openalex' else 3200)):
            yield batch
            batch = []
        batch.append(query)
    if batch:
        yield batch


def endpoint(provider, terms):
    query = '('+' OR '.join(f'"{x}"' for x in terms)+')'
    if provider == 'openaire':
        return 'https://api.openaire.eu/graph/v3/research-products?'+urlencode(
            dict(mainTitle=query, type='publication', pageSize=100))
    return 'https://api.openalex.org/works?'+urlencode(
        dict(filter='title.search:'+query, select='id,title,authorships,publication_year,doi', per_page=100))


def candidate(provider, r, checked):
    if provider=='openaire':
        title = r.get('mainTitle')
        authors = [' '.join((a['name'],a['surname'])) if a.get('name') and a.get('surname')
                   else a.get('fullName') for a in r.get('authors') or []]
        year = str(r.get('publicationDate') or '')[:4]
        doi = next((p['value'] for p in r.get('pids') or []
                    if p.get('scheme')=='doi' and p.get('value')), '')
        url = 'https://explore.openaire.eu/search/publication?articleId='+quote(r['id'],safe=':') if r.get('id') else ''
    else:
        title = r.get('title')
        authors = [(a.get('author') or {}).get('display_name') for a in r.get('authorships') or []]
        year = str(r.get('publication_year') or '')
        doi = r.get('doi') or ''
        url = r.get('id') or ''
        if not re.fullmatch('https://openalex[.]org/W[0-9]+',url):
            return None
    doi = re.sub(r'^https?://(?:dx\.)?doi\.org/', '', doi, flags=re.I)
    if not re.fullmatch(r'10\.\d{4,9}/\S+',doi):
        doi = ''
    if doi and provider=='openaire':
        url = 'https://doi.org/'+doi
    if not title or not url:
        return None
    return dict(provider=provider, title=title, authors='; '.join(a for a in authors if a),
                year=year if re.fullmatch(r'\d{4}',year) else '', url=url, doi=doi, checkedAt=checked)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url):
    req = Request(url,headers={'User-Agent':'Katedra-Lite/1.0 (bibliographic discovery)'})
    limit=16*1024*1024
    with build_opener(NoRedirect).open(req,timeout=35) as res:
        raw=res.read(limit+1)
    if len(raw)>limit:
        raise ValueError('Response too large')
    data=json.loads(raw)
    if not isinstance(data,dict) or not isinstance(data.get('results'),list):
        raise ValueError('Missing results')
    return data


def retry_after(value, now):
    if value and value.isdigit():
        return now + max(60,int(value))
    try:
        return max(now+60,parsedate_to_datetime(value).timestamp())
    except (ValueError,TypeError,AttributeError):
        return now+3600


def rank(query, rows):
    # Route a combined OR response by title words. This is not a match verdict.
    terms=set(query.split())
    def score(row):
        title=normalize(row['title'])
        tokens=set(title.split())
        return (query==title, len(terms&tokens)/len(terms|tokens))
    return [r for r in sorted(rows,key=score,reverse=True) if score(r)[1]>=.4][:5]


def discover(folder, out, provider):
    cache=out/(provider+'-cache')
    cache.mkdir(parents=True,exist_ok=True)
    state_path=cache/'limits.json'
    state=json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    lookup={}
    missing=[]
    for f in sorted(folder.glob('*.json')):
        for s in json.loads(f.read_text(encoding='utf8'))['sources']:
            if any((s.get(k) or '').strip() for k in ('urlOrDoi','doi','url')):
                continue
            ref=dict(work=f.name,id=s['id'])
            title=normalize(s.get('title') or '')
            if not title or len(title.encode())>1400:
                missing.append(ref)
            else:
                lookup.setdefault(title,[]).append(ref)
    results=[]
    attempts=[]
    def checkpoint():
        save(out/(provider+'.json'),results)
        save(out/(provider+'-log.json'),dict(provider=provider,updatedAt=stamp(),missingTitleOrOversize=missing,
             eligible=sum(map(len,lookup.values())),unique=len(lookup),attempts=attempts,limits=state))
    for terms in batches(lookup,provider):
        url=endpoint(provider,terms)
        path=cache/(hashlib.sha256(url.encode()).hexdigest()+'.json')
        record=dict(titles=terms,sources=[ref for t in terms for ref in lookup[t]],at=stamp())
        attempts.append(record)
        if path.exists():
            record['status']='cached'
            batch=json.loads(path.read_text(encoding='utf8'))
        else:
            now=time.time()
            times=[t for t in state.get('requests',[]) if t>now-3600]
            if provider=='openaire' and len(times)>=55:
                state['retryAt']=max(state.get('retryAt',0),times[-55]+3601)
            if state.get('retryAt',0)>now:
                record['status']='deferred'
                continue
            time.sleep(max(0,(times[-1] if times else 0)+1.2-now))
            state['requests']=times+[time.time()]
            save(state_path,state)
            try:
                payload=fetch(url)
            except HTTPError as e:
                record.update(status='http_error',code=e.code)
                if e.code in (401,403,429,503) or e.headers.get('Retry-After'):
                    state['retryAt']=retry_after(e.headers.get('Retry-After'),time.time())
                    state['lastError']=dict(at=record['at'],code=e.code)
                    save(state_path,state)
                checkpoint()
                continue
            except (OSError,URLError,HTTPException,ValueError) as e:
                record.update(status='failed',error=type(e).__name__)
                checkpoint()
                continue
            checked=stamp()
            batch=dict(total=(payload.get('header') or {}).get('numFound',(payload.get('meta') or {}).get('count')),
                       rows=[c for r in payload['results'] if (c:=candidate(provider,r,checked))])
            save(path,batch)
            record['status']='fetched'
        record['total']=batch['total']
        record['returned']=len(batch['rows'])
        for term in terms:
            for c in rank(term,batch['rows']):
                results.extend(dict(c,**ref) for ref in lookup[term])
        checkpoint()
    save(state_path,state)
    checkpoint()
    return len(results)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--provider',choices=['openalex','openaire'],default='openalex')
    args=parser.parse_args()
    print(discover(args.folder,args.output,args.provider))
