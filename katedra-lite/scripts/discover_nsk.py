"""Croatian National and University Library (NSK) SRU catalogue candidates.
Only public bibliographic title/author terms leave the machine. Run --offline
to replay the recorded responses. An SRU record is not a full text.
"""
import argparse
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request
import xml.etree.ElementTree as ET

BASE = 'https://katalog.nsk.hr/view/sru/385BUKINET_ZANSK'
MARC = '{http://www.loc.gov/MARC21/slim}'
SRU = '{http://www.loc.gov/zing/srw/}'
LIMIT = 4*1024*1024
RECORD = re.compile(r'99\d{12,18}')
DELAY = 10.1


def norm(text):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFC',text).lower()))


def union_search(title):
    """Manual search only. Never return this as a source address."""
    terms=" ".join(re.findall(r"[^\W_]+",str(title or "")))[:220].strip()
    if not terms:
        return None
    return "https://katalog.bukinet.hr/discovery/search?"+urlencode({
        "vid":"385BUKINET_NETWORK:VU1_UNION","query":"title,contains,"+terms})


def request_url(query, maximum=50):
    return BASE+'?'+urlencode(dict(operation='searchRetrieve',version='1.2',
                                   recordSchema='marcxml',query=query,maximumRecords=maximum))


def record_url(identifier):
    if not RECORD.fullmatch(identifier):
        raise ValueError('NSK MMS identifier required')
    return request_url('alma.mms_id='+identifier,1)


def expression(source):
    title=norm(source['title']).split()
    if not title:
        return ''
    # An edition may omit the subtitle. Limit terms in a long title.
    clause='alma.title="'+' '.join(title[:7])+'"'
    if len(title)<4:
        family=norm(source['authors'].split(',')[0])
        if family and len(family.split())<4:
            clause='('+clause+' AND alma.creator="'+family+'")'
    return clause


def groups(rows):
    by_query={}
    for row in rows:
        clause=expression(row['original'])
        if clause:
            by_query.setdefault(clause,[]).append(row)
    current=[]
    for clause in by_query:
        trial=request_url(' OR '.join(current+[clause]))
        if current and (len(current)==6 or len(trial)>1250):
            yield request_url(' OR '.join(current)), [r for q in current for r in by_query[q]]
            current=[]
        current.append(clause)
    if current:
        yield request_url(' OR '.join(current)), [r for q in current for r in by_query[q]]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path,data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def collect(rows,directory,offline=False,queries=None):
    directory.mkdir(exist_ok=True,parents=True)
    log=directory/'requests.json'
    requests=json.loads(log.read_text(encoding='utf8')) if log.exists() else {}
    for url, subset in queries if queries is not None else groups(rows):
        if url in requests or offline:
            continue
        if any(r['status'] in (403,429,503) for r in requests.values()):
            break
        last=max((r['finished'] for r in requests.values()),default=0)
        time.sleep(max(0,last+DELAY-time.time()))
        key=sha(url.encode())+'.xml'
        info=dict(file=key,status=0,count=len(subset))
        try:
            request=Request(url,headers={'User-Agent':'Katedra-Lite/1.0 (academic catalogue SRU client)'})
            with build_opener(NoRedirect).open(request,timeout=22) as response:
                data=response.read(LIMIT+1)
            if len(data)<=LIMIT:
                (directory/key).write_bytes(data)
                info.update(status=200,sha256=sha(data))
        except HTTPError as e:
            info.update(status=e.code)
        except (URLError,HTTPException,OSError) as exc:
            info.update(error=type(exc).__name__)
        info.update(checkedAt=datetime.now(timezone.utc).isoformat(timespec='seconds'),finished=time.time())
        requests[url]=info
        save(log,requests)
        print(len(requests),info['status'],key[:8],flush=True)
    return requests


def fields(record,tag):
    return record.findall(f'{MARC}datafield[@tag="{tag}"]')


def value(record,code):
    return ' '.join((s.text or '').strip() for s in record.findall(f'{MARC}subfield[@code="{code}"]')).strip()


def control(record,tag):
    return record.findtext(f'{MARC}controlfield[@tag="{tag}"]','')


def isbn_ok(value):
    if re.fullmatch(r'97[89]\d{10}',value):
        return sum(int(c)*(1 if i%2==0 else 3) for i,c in enumerate(value))%10==0
    if re.fullmatch(r'\d{9}[\dX]',value):
        return sum((10 if c=='X' else int(c))*(10-i) for i,c in enumerate(value))%11==0
    return False


def parse_record(record):
    identifier=control(record,'001')
    if not RECORD.fullmatch(identifier) or len(fields(record,'245'))!=1:
        return None
    title=fields(record,'245')[0]
    main=value(title,'a').rstrip(' :/')
    subtitle=value(title,'b').rstrip(' /')
    if not main:
        return None
    names=[]
    for tag in ('100','110','700','710'):
        for field in fields(record,tag):
            role=value(field,'4').lower()
            author=value(field,'a').rstrip(' ,')
            if author and (not role or 'aut' in role.split()) and author not in names:
                names.append(author)
    imprint=[f for f in fields(record,'264') if f.get('ind2')=='1'] or fields(record,'260')
    host=fields(record,'773')
    publisher=value(imprint[0],'b').rstrip(' ,') if imprint else ''
    imprints=[]
    for field in imprint:
        place=''
        for sub in field.findall(MARC+'subfield'):
            if sub.get('code')=='a':
                place=(sub.text or '').strip(' :[]')
            if sub.get('code')=='b':
                imprints.append({'place':place,'publisher':(sub.text or '').strip(' :,;')})
    journal=value(host[0],'t').rstrip(' ,') if host else ''
    issue=value(host[0],'g') if host else ''
    date=value(imprint[0],'c') if imprint else ''
    fixed=control(record,'008')[7:11]
    years=set(re.findall(r'(?<!\d)([12]\d{3})(?!\d)',date))
    if re.fullmatch(r'[12]\d{3}',fixed):
        years.add(fixed)
    years.update(re.findall(r'\(([12]\d{3})\)',issue))
    isbns=[]
    for f in fields(record,'020'):
        isbn=re.sub(r'[\s-]','',value(f,'a').split('(')[0].strip(' :/'))
        if isbn_ok(isbn):
            isbns.append(isbn)
    edition='; '.join(value(f,'a') for f in fields(record,'250'))
    return dict(provider='nsk',recordId=identifier,url=record_url(identifier),doi='',
                title=main+(': '+subtitle if subtitle else ''),mainTitle=main,subtitle=subtitle,
                authors='; '.join(names),byline=value(title,'c'),year=next(iter(years)) if len(years)==1 else '',
                years=sorted(years),venue=journal or publisher,publisher=publisher,issue=issue,
                imprints=imprints,edition=edition,isbn=isbns[0] if isbns else '',isbns=isbns)


def parse(data):
    if len(data)>LIMIT or re.search(br'<!DOCTYPE|<!ENTITY',data,re.I):
        raise ValueError('Unsafe SRU response')
    root=ET.fromstring(data)
    if root.tag!=SRU+'searchRetrieveResponse' or root.find(SRU+'diagnostics') is not None:
        raise ValueError('SRU diagnostic')
    count=int(root.findtext(SRU+'numberOfRecords',''))
    rows=root.findall(f'{SRU}records/{SRU}record/{SRU}recordData/{MARC}record')
    return count,[item for row in rows if (item:=parse_record(row))]


def replay(rows,directory,requests,queries=None):
    results=[]
    attempts=[]
    for url, subset in queries if queries is not None else groups(rows):
        info=requests.get(url,{})
        path=directory/(sha(url.encode())+'.xml')
        attempt=dict(queryUrl=url,targets=[dict(work=s['work'],id=s['id']) for s in subset],
                     status='unavailable')
        attempts.append(attempt)
        if (info.get('status')!=200 or info.get('file')!=path.name or not path.is_file()
                or path.is_symlink() or path.stat().st_size>LIMIT):
            continue
        data=path.read_bytes()
        if sha(data)!=info.get('sha256'):
            attempt.update(status='stale')
            continue
        try:
            count,catalog=parse(data)
        except (ValueError,ET.ParseError):
            attempt.update(status='diagnostic')
            continue
        attempt.update(status='truncated' if count>len(catalog) else 'read',records=count)
        for target in subset:
            q=norm(target['original']['title'])
            for item in catalog:
                score=max(SequenceMatcher(None,q,norm(item[k])).ratio() for k in ('title','mainTitle'))
                if score<.62 and not norm(item['title']).startswith(q+' '):
                    continue
                results.append(dict(**target,**item,queryUrl=url,sha256=info['sha256'],
                                    checkedAt=info['checkedAt'],similarity=round(score,4),
                                    complete=attempt['status']=='read'))
    return results,attempts


def fallback(rows,attempts):
    # Some SRU configurations reject mixed title and creator queries.
    # Retry diagnostics as plain title disjunctions; isolate broad short titles.
    failures={a['queryUrl'] for a in attempts if a['status']=='diagnostic'}
    for url,subset in groups(rows):
        if url not in failures:
            continue
        phrases={}
        singles=[]
        for row in subset:
            q=norm(row['original']['title']).split()
            phrase='alma.title="'+' '.join(q[:7])+'"'
            if len(q)==1:
                singles.append((phrase,row))
            else:
                phrases.setdefault(phrase,[]).append(row)
        if phrases:
            yield request_url(' OR '.join(phrases)),[r for group in phrases.values() for r in group]
        for phrase,row in singles:
            yield request_url(phrase),[row]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('targets',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args()
    directory=args.output/'library-cache'
    rows=json.loads(args.targets.read_text(encoding='utf8'))
    requests=collect(rows,directory,args.offline)
    data,attempts=replay(rows,directory,requests)
    retry=list(fallback(rows,attempts))
    if retry:
        requests=collect(rows,directory,args.offline,retry)
        extra,log=replay(rows,directory,requests,retry)
        data+=extra
        attempts+=log
    save(args.output/'library.json',data)
    save(args.output/'library-log.json',attempts)
    save(args.output/'library-review.json',[
        dict(work=row['work'],id=row['id'],manualSearch=union_search(row['original']['title']))
        for row in rows])
    print(json.dumps(dict(records=len(data),targets=len({(s['work'],s['id']) for s in data}),
                          searched=len({(s['work'],s['id']) for a in attempts
                                        if a['status'] in ('read','truncated') for s in a['targets']}))))


if __name__=='__main__':
    main()
