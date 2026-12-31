"""Audit Katedra passage inventories from stdin against local material only."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from paraphrase_review import PARAPHRASE_REASONS, paraphrase_reasons, sentences
from numeric_context import numeric_reasons, NUMERIC_REASONS
from document_identity import check_identity
from passage_audit import audit_passage, _citations, _numbers, _percentages, _negative


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def valid_document(doc):
    text = doc.get('text') if isinstance(doc, dict) else None
    if not text or not isinstance(text,str) or sha(text) != doc.get('textSha256'):
        return False
    if doc.get('kind') == 'PDF':
        return bool(doc.get('pages')) and '\f'.join(doc['pages']) == text
    return doc.get('kind') == 'HTML' and not doc.get('pages')


def hypothesis(text, source):
    """Select the sentence(s) containing the cited author and year. Never drop negation or quietly truncate."""
    year = str(source.get('year') or '')
    groups = []
    # Hide punctuation within citations before detecting sentence boundaries.
    masked = re.sub(r'\([^()]*\)', lambda m:'_'*len(m[0]), text)
    start = 0
    for end in [m.end() for m in re.finditer(r'[.!?]\s+(?=[A-ZČĆŠĐŽ])', masked)] + [len(text)]:
        part = text[start:end]
        start = end
        if not year or not any(re.search(r'(?<!\w)'+re.escape(year)+r'(?!\w)', c)
                               for c in re.findall(r'\([^()]+\)',part)):
            continue
        # Two unrelated works in the same year must not share a hypothesis.
        matched = []
        calls, count = _citations(part, source, matched=matched)
        if source.get('authors') and not (count and (calls or matched)):
            continue
        # Parentheses can also contain measurements and date ranges.
        def remove_citation(m):
            if re.search(r'%|‰|€|\d\s*[-–]\s*\d{4}\b', m[0]):
                return m[0]
            if not re.search(r'(?<!\w)' + re.escape(year) + r'(?!\w)', m[0]):
                return m[0]
            return '' if _citations(part[max(0,m.start()-100):m.end()],source)[1] else m[0]
        groups.append(re.sub(r'\([^()]+\)', remove_citation, part).strip())
    return ' '.join(groups).strip() or text


def _search_terms(text):
    # A short prefix accommodates case endings, but two exact long words
    # are still required. Common administrative words alone carry little signal.
    common = {'godine','godina','godinu','godini','prema','odnosno','također',
              'kojima','nakon','prilikom','između','tijekom','navodi','navode',
              'hrvatske','hrvatska','republike','hrvatskoj','hrvatsku','strane',
              'ovoga','prije','području','sustava','jedan','među','godinama'}
    return {w for w in re.findall(r'[^\W\d_]{5,}', text.casefold()) if w not in common}


def _search_windows(text):
    # Literal contiguous slices only. Avoid cutting off the start of sentences
    # where possible, and never cross a PDF page boundary.
    boundaries = [0]
    for match in re.finditer(r'(?<=[.!?])\s+(?=[A-ZČĆĐŠŽ])|\n\s*\n',text):
        if match.end()-boundaries[-1]>=90:
            boundaries.append(match.end())
    boundaries.append(len(text))
    for start, end in zip(boundaries,boundaries[1:]):
        for i in range(start,end,350):
            chunk = text[i:i+550].strip()
            if len(chunk)>=45:
                yield chunk


def _unlocated_search(text, source, doc, retriever=None):
    """Conservative retrieval lead, not a reconstruction of a cited locator."""
    matched = []
    calls, _ = _citations(text, source, matched=matched)
    if calls or not matched:
        return None
    masked = re.sub(r'\([^()]*\)', lambda m:'_'*len(m[0]), text)
    start = 0
    claims = []
    for end in [m.end() for m in re.finditer(r'[.!?]\s+(?=[A-ZČĆŠĐŽ])', masked)] + [len(text)]:
        if any(start <= pos < end for pos,_ in matched):
            claims.append(re.sub(r'\([^()]*?(?:\d{4}|b\. g\.)[^()]*\)', '', text[start:end]).strip())
        start = end
    claim=' '.join(claims)
    words=_search_terms(claim)
    if len(words)<3:
        return None
    stems={w[:6] for w in words}
    best=None
    for page,raw in enumerate(doc.get('pages') or [doc['text']],1):
        for chunk in _search_windows(raw):
            observed=_search_terms(chunk)
            exact=words & observed
            overlap=stems & {w[:6] for w in observed}
            if len(exact)<2 or len(overlap)<3 or not any(len(w)>=7 for w in exact):
                continue
            score=len(exact)+len(overlap)
            if not best or score>best[0]:
                best=(score,chunk,[page] if doc.get('pages') else [],claim,'lexical')
    # Translation may leave no shared words. Restrict this fallback to short
    # HTML passages and keep it outside the locator and support decisions.
    if not best and retriever and doc.get('kind')=='HTML':
        sections=[line for line in doc['text'].splitlines() if line.strip()][:800]
        lead, score = retriever.select(claim,sections,'',limit=48)
        if lead and score is not None and .85<=score<=1 and any(lead in s for s in sections):
            best=(score,lead,[],claim,'embedding')
    return best


def run(items, docs, model=None, retriever=None):
    valid = {k:v for k,v in docs.items() if valid_document(v)}
    result = []
    for item in items:
        sources = {s['id']:s for s in item['sources']}
        if len(sources) != len(item['sources']) or not all(sources):
            raise ValueError('duplicate or empty source IDs')
        docs_by_id = {i:valid.get(s.get('urlOrDoi') or s.get('url'),{}) for i,s in sources.items()}
        identities = {i:check_identity(s,docs_by_id[i]) for i,s in sources.items()}
        # Keep citation parsing tied to the original byline after a registry correction.
        cited = dict(sources)
        for action in item.get('actions', []):
            if action.get('status')=='repaired':
                i=action['id']
                if not all(sources[i].get(k)==v for k,v in action['proposed'].items()):
                    raise ValueError('stale bibliographic repair')
                cited[i]={**sources[i],**action['original']}
        for dispute in item.get('disputes', []):
            if dispute.get('linked') and dispute['id'] in docs_by_id:
                docs_by_id[dispute['id']]={}
        checks = []
        for line in item['lines']:
            text = line['text']
            for i in line['ids']:
                s = cited[i]
                doc = docs_by_id[i]
                candidates = []
                row = audit_passage(text,s,doc,candidates=candidates)
                exact = row.pop('raw_excerpt','')
                if exact and exact not in doc.get('text',''):
                    raise ValueError('excerpt not in selected document')
                claim = hypothesis(text,s)
                # Descriptive HTML locators may be translations. Offer a separate search
                # lead for inspection, never a resolved locator or evidence for the gate.
                if (retriever and not exact and row['locator'] and doc.get('kind') == 'HTML'
                        and re.search(r'odjeljak|odlom|načel',row['locator'],re.I)):
                    sections = [v for v in doc['text'].splitlines() if v.strip()][:800]
                    lead, score = retriever.select(row['locator'] + ' ' + claim, sections, '',limit=240)
                    if lead and lead in doc['text']:
                        row['searchLead'] = {'text':lead,'score':score,'unverified':True}
                if retriever and exact:
                    selected, score = retriever.select(claim, candidates, exact)
                    if selected not in doc['text'] or not any(selected in section for section in candidates):
                        raise ValueError('candidate outside source locator')
                    exact = selected
                    row.update(excerpt=' '.join(exact.split()), retrievalScore=score)
                if not exact and doc and not row['locator'] and 'citation_not_matched' in row['reasons']:
                    lead = _unlocated_search(text,s,doc,retriever)
                    if lead:
                        score,exact,pages,claim,method = lead
                        if exact not in doc['text']:
                            raise ValueError('search lead outside document')
                        reasons = [r for r in row['reasons'] if r!='citation_not_matched']
                        reasons.extend(['missing_locator','unlocated_search'])
                        if any(j != i and sources[j].get('authors') == s.get('authors') and
                               sources[j].get('year') == s.get('year') for j in line['ids']):
                            reasons.append('ambiguous_source')
                        missing = sorted(_numbers(claim)-_numbers(exact))
                        if missing:
                            reasons.append('numbers_not_found')
                        if _percentages(claim)-_percentages(exact):
                            reasons.append('percentage_context_not_found')
                        if _negative(claim)!=_negative(exact):
                            reasons.append('possible_negation_mismatch')
                        row.update(status='review',excerpt=' '.join(exact.split()),physical_pages=pages,
                                   reasons=reasons,missing_numbers=missing,
                                   searchLead=dict(text=exact,score=score,unverified=True,method=method))
                if exact:
                    # Retrieval can replace the initial excerpt. Recompute context on the final pair.
                    warnings = numeric_reasons(claim, exact) + paraphrase_reasons(claim, exact)
                    row['reasons'] = [r for r in row['reasons'] if r not in NUMERIC_REASONS and r not in PARAPHRASE_REASONS] + warnings
                    if row['status'] != 'unresolved':
                        row['status'] = 'review' if row['reasons'] else 'located'
                    row['raw_excerpt'] = exact
                    if re.search(r'[\x00-\x08\x0e-\x1f]', exact):
                        row['reasons'].append('garbled_text')
                        row['status'] = 'review'
                row.update(p=line['p'], id=i, paragraphHash=sha(text),claim=claim,
                           excerptHash=sha(exact) if exact else None, semantic_verified=False)
                if model and exact and 'garbled_text' not in row['reasons']:
                    row['inference'] = model.assess(row['excerpt'],claim)
                    parts = sentences(claim)
                    if 1 < len(parts) <= 4:
                        row['sentenceChecks'] = [dict(claim=part, inference=model.assess(row['excerpt'],part))
                                                 for part in parts]
                else:
                    row['inference'] = {'label':'garbled' if 'garbled_text' in row['reasons'] else 'disabled' if exact else 'no_pair'}
                checks.append(row)
        result.append(dict(name=item['name'],identities=identities,checks=checks))
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--documents',type=Path,required=True)
    p.add_argument('--model',type=Path)
    p.add_argument('--retriever', type=Path)
    for option in ('--receipts','--profile','--second-model'):
        p.add_argument(option,type=Path)
    args = p.parse_args()
    retriever = None
    if args.retriever:
        from local_inference import Retriever
        retriever = Retriever(args.retriever)
    model = None
    if args.model:
        from local_inference import Inference
        model = Inference(args.model)
    items = json.load(sys.stdin)
    docs = json.loads(args.documents.read_text(encoding='utf8'))
    results = run(items,docs,model,retriever)
    if args.second_model:
        from second_read import compare
        from local_inference import Inference
        compare(dict(independentVerification=False,results=results),Inference(args.second_model))
    if args.receipts:
        from reviewed_source import reviewed_source
        trusted = {}
        for receipt in json.loads(args.receipts.read_text(encoding='utf8')):
            key = (receipt['work'],receipt['id'])
            if key in trusted:
                raise ValueError('duplicate review')
            trusted[key] = receipt
        for item, result in zip(items, results):
            work = Path(item['name']).stem
            result['receipts'] = {}
            for s in item['sources']:
                r = trusted.get((work,s['id']))
                if r:
                    doc = docs.get(s.get('urlOrDoi') or s.get('url'))
                    result['receipts'][s['id']] = reviewed_source(dict(s,work=work),doc,r)
    if args.profile:
        from semantic_triage import apply_profile
        profile=json.loads(args.profile.read_text(encoding='utf8'))
        for item,result in zip(items,results):
            apply_profile(result,item['lines'],profile)
    print(json.dumps(results,ensure_ascii=False))
