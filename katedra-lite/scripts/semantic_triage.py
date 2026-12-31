"""Portable, review-only classification. No passage can be approved here."""
from paraphrase_review import paraphrase_reasons, sentence_flags
from numeric_context import numeric_reasons
import math
import re
import hashlib

VERSION = 1
LABELS = {'supported', 'interpretation', 'partial', 'unknown', 'unsupported'}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def tokens(text):
    return set(re.findall(r"[^\W\d_]{4,}", text.casefold()))


def features(text, row):
    cited = row is not None
    r = row or {}
    claim = r.get('claim') or text
    quote = r.get('excerpt','')
    w = tokens(claim)
    q = tokens(quote)
    nums = set(re.findall(r'(?<!\w)\d+(?:[.,]\d+)?',claim))
    observed = set(re.findall(r'(?<!\w)\d+(?:[.,]\d+)?',quote))
    scores = [r.get(key,{}).get('scores',{}) for key in ('inference','secondInference')]
    def has(pattern):
        return int(bool(re.search(pattern,claim,re.I)))
    x = {
        'cited':int(cited), 'length': min(len(claim)/500,2), 'digits':min(3,len(nums)),
        'overlap':len(w & q)/max(1,len(w)), 'num_match':len(nums & observed)/max(1,len(nums)),
        'unmatched_number':int(bool(nums-observed)),
        'similarity':(r.get('retrievalScore') or .80)-.80,
        'quotation':has('„|»|“'), 'question':has(r'\?'),
        'time':has(r'\b(?:19|20)\d\d\b'),
        'conditional':has(r'\b(?:ako|kad bi|kada bi|bi se|mogl\w*|može|mogao|trebalo|pretpostav\w*)\b'),
        'reading':has(r'\b(?:smatram|tumačim|zaključujem|razlikujem|uspoređujem|predlažem|promatram|čitam|ovdje|otuda|zato|stoga|tome|znači|dakle)\b'),
        'assertion':has(r'\b(?:broj\w*|postot\w*|udjel\w*|ispitan\w*|većina|proved\w*|izvješ\w*|analiziran\w*|ukupno|utvrđen\w*)\b'),
        'attribution':has(r'\b(?:prema|navod\w*|opisuje|navodi|tvrdi|pokaz\w*|članku|propis\w*)\b'),
        'contrast':has(r'\b(?:ali|nasuprot|međutim|ipak|premda|nego|dok|razlik\w*)\b'),
        'negative':has(r'\b(?:ne|nije|nisu|nikad|nema|bez)\b'),
        'quote_missing':int(cited and not quote),
    }
    for i,score in enumerate(scores):
        for label in ('entailment','contradiction','neutral'):
            x[str(i)+label]=score.get(label,0)
    for reason in ('multiple_citations','numbers_not_found','causal_claim','possible_negation_mismatch',
                   'frequency_claim','universal_claim','no_lexical_overlap','secondary_anchor','strong_inference'):
        x[reason]=int(reason in r.get('reasons',[]))
    return x


def support_features(x):
    # Train only on pairs with an actual extract. Neither work/source identity
    # nor the majority of uncited interpretations should act as a shortcut.
    values = {k:x[k] for k in (
        'similarity', 'overlap', 'num_match', 'multiple_citations',
        'possible_negation_mismatch', 'frequency_claim', 'attribution',
        'negative', 'conditional', 'assertion', 'length')}
    return dict(values, strongest=max(x['0entailment'], x['1entailment']),
                weakest=min(x['0entailment'], x['1entailment']),
                opposition=max(x['0contradiction'], x['1contradiction']))


_ARTICLE = re.compile(r'\b(?:čl\.|član(?:ak|ka|ku|kom)|art(?:icle|ikel|\.)?)\s*(\d+)(?!\w|[.,]\d)',re.I)


def _article_numbers_only(row):
    """Treat explicit article references as locators, never as measured values."""
    locator = row.get('locator', '')
    # Only explicit single articles or range endpoints, never interpolated numbers.
    endpoints = set(_ARTICLE.findall(locator))
    for m in _ARTICLE.finditer(locator):
        tail = re.match(r'\s*[–—-]\s*(\d+)\b',locator[m.end():])
        if tail:
            endpoints.add(tail[1])
    claim = row.get('claim','')
    cited = set(_ARTICLE.findall(claim))
    return bool(cited and cited <= endpoints and not re.search(r'\d', _ARTICLE.sub('',claim)))


def _matching_quantity(row):
    """Extra corroboration in HR/EN provisions with spelled-out quantities."""
    pairs = (('dvije|dva', 'two'), ('tri', 'three'), ('četiri', 'four'), ('pet', 'five'),
             ('šest', 'six'), ('sedam', 'seven'), ('osam', 'eight'), ('devet', 'nine'),
             ('deset', 'ten'), ('trećin[aeiu]', r'one[- ]third'), ('polovic[aeiu]', 'half'))
    def present(text, index):
        return {i for i, pair in enumerate(pairs)
                if re.search(r'\b(?:'+pair[index]+r')\b', text, re.I)}
    claim = present(row['claim'], 0)
    return bool(claim and claim == present(row['excerpt'], 1))


def _corroborated(x, row, support, concern):
    """Select additional passages to read, never certify an entailment."""
    if (support is None or concern >= .5 or not (row.get('locator') or '').strip()
            or not row.get('raw_excerpt') or not row.get('claim','').strip()):
        return False
    for key in ('inference', 'secondInference'):
        if row.get(key, {}).get('label') == 'contradiction':
            return False
        scores = row.get(key, {}).get('scores', {})
        values = [scores.get(k, -1) for k in ('entailment', 'neutral', 'contradiction')]
        if not all(0 <= v <= 1 for v in values) or abs(sum(values)-1) > .001:
            return False
    if x['unmatched_number'] and not _article_numbers_only(row):
        return False
    if (x['multiple_citations'] or x['possible_negation_mismatch']
            or x['universal_claim'] or x['frequency_claim'] or x['strong_inference']):
        return False
    if set(row['reasons']) & {'numbers_not_found', 'inferred_opening_leaf',
                              'percentage_context_not_found', 'amendment_needs_review'}:
        return False
    evidence = support_features(x)
    positive, negative = evidence['strongest'], evidence['opposition']
    if negative >= .1 or x['similarity'] <= 0 or support < .5:
        return False
    if positive >= .5:
        return True
    # When a provision has no lexical overlap, require an additional anchor
    # before even placing nearly neutral translations on the reading list.
    if positive < .03:
        return (support >= .65 and negative < .02 and x['similarity'] >= .075
                and _ARTICLE.search(row['locator']) is not None and _matching_quantity(row))
    # Capped bonuses keep a single very high retrieval score from dominating.
    retrieval = min(1., x['similarity'] / .08)
    inference = min(1., positive / .15)
    ranking = support + .2 * (retrieval + inference) - negative
    return ((support >= .6 or negative < .01) and positive >= 2 * negative
            and x['similarity'] >= .02 and ranking >= .8)



def score(x,head):
    z = head['intercept'] + sum(x[k]*v for k,v in head['weights'].items())
    if not math.isfinite(z):
        raise ValueError('invalid review profile')
    return 1/(1+math.exp(-max(-40,min(40,z))))


def _quote_words(value):
    # Only repair a hyphen at a physical line break. Preserve all words and numbers.
    return re.findall(r'\w+',re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', value).casefold())


def _layout_flags(raw):
    flags=[]
    if re.search(r'\b(?:godina|vol\.?)\s*\d+.{0,30}\b(?:broj|no\.?)\s*\d+.{0,18}\b(?:str\.|pp\.)\s*\d+\s*[-–]\s*\d+',
                 ' '.join(raw.split()),re.I):
        flags.append('journal_header')
    # Separate columns interleaved by PDF extraction can form an invented sentence.
    if sum(bool(re.search(r'\S[ \t]{3,}\S',line)) for line in raw.splitlines()) >= 2:
        flags.append('possible_mixed_columns')
    return flags


def classify(text,row,profile):
    if profile.get('version')!=VERSION:
        raise ValueError('unknown review profile')
    x=features(text,row)
    interpretation=score(x,profile['interpretation'])
    concern=score(x,profile['concern'])
    support = (score(support_features(x), profile['support'])
               if row and row.get('raw_excerpt') and profile.get('support') else None)
    flags=[]
    basis = None
    if row:
        if row.get('paragraphHash')!=digest(text) or not row.get('raw_excerpt') or digest(row['raw_excerpt'])!=row.get('excerptHash') or ' '.join(row['raw_excerpt'].split())!=row.get('excerpt'):
            flags.append('missing_or_stale')
        if 'unlocated_search' in row['reasons']:
            flags.append('unlocated_search')
        if 'garbled_text' in row['reasons']:
            flags.append('garbled_text')
        claim=row['claim']
        quote=row['excerpt']
        raw=row.get('raw_excerpt') or ''
        flags.extend(_layout_flags(raw))
        literal=len(claim.split())>=12 and _quote_words(claim)==_quote_words(raw)
        if raw and not literal:
            flags.extend(paraphrase_reasons(claim, quote))
            flags.extend(numeric_reasons(claim, quote))
            flags.extend(sentence_flags(row))
        # Numeric conflicts are inspected in context, never inferred from an isolated mismatch.
        if x['unmatched_number'] and 'numbers_not_found' in row['reasons']:
            flags.append('check_quantity')
        if set(row['reasons']) & {'printed_page_not_found','article_not_found','pdf_page_not_found','ambiguous_article','invalid_range'}:
            flags.append('incomplete_locator')
        if not literal and re.search(r'\b(?:najčešć\w*|najcitiran\w*|najpoznatij\w*)\b',text,re.I):
            flags.append('check_frequency_evidence')
        if re.search(r'\biskusnij\w*',text,re.I) and re.search(r'\b(?:older|älter\w*|starij\w*)\b',quote,re.I):
            flags.append('age_vs_experience')
        if row.get('inference',{}).get('label')=='contradiction' and row.get('secondInference',{}).get('label')=='contradiction':
            flags.append('check_polarity')
    if not row:
        # An interpretive paragraph can still assert a factual list of cases.
        for sentence in re.split(r'[.!?\n]', text):
            if (sentence.count(',') >= 2 and
                    re.search(r'\b(?:primjenjuj\w*|obuhvaća\w*|uključuj\w*|pripadaju|čine|ubrajaju|svrstavaju)\b', sentence, re.I)):
                flags.append('check_list_scope')
                break
        factual = flags or x['assertion'] or x['digits'] or re.search(r'\b(?:objavljen\w*|podat\w+|utvrđen\w+|istraživanja pokazuju)\b', text, re.I)
        label='interpretation_candidate' if not factual and interpretation>=.5 and concern<.5 else 'uncited_review'
    elif flags or concern>=.75:
        label='priority_review'
    elif literal and not x['multiple_citations'] and max(x['0contradiction'],x['1contradiction']) < .2:
        label='support_candidate'
        basis='verbatim'
    elif interpretation>=.5:
        label='interpretation_candidate'
    # A paragraph-level reference often qualifies one sentence only. Embedding
    # similarity by itself is not evidence that the proposition follows.
    elif max(x['0entailment'],x['1entailment'])>=.8 and max(x['0contradiction'],x['1contradiction'])<.2:
        label='support_candidate'
        basis='nli'
    elif _corroborated(x, row, support, concern):
        label='support_candidate'
        basis='paired_rank'
    elif max(x['0contradiction'],x['1contradiction']) >= .2:
        label='context_review'
    elif set(row['reasons']) & {'possible_negation_mismatch','frequency_claim','numbers_not_found','strong_inference','multiple_citations'}:
        label='context_review'
    else:
        label='context_review'
    return dict(label=label,flags=flags,concern=round(concern,5),interpretation=round(interpretation,5),
                supportBasis=basis, supportRanking=None if support is None else round(support,5),
                semantic_verified=False)


def apply_profile(item, lines, profile):
    """Apply the appropriate held-out model to every passage, including uncited prose."""
    work=item['name']
    if work in profile['trainingWorks']:
        model=profile['heldOut'][work]
        if work in model['trainingWorks']:
            raise ValueError('leakage across works')
    else:
        model=profile['all']
    lookup={line['p']:line['text'] for line in lines}
    for r in item['checks']:
        r['triage']=classify(lookup[r['p']],r,model)
    item['uncitedReview']=[dict(p=l['p'],**classify(l['text'],None,model))
        for l in lines if not l['ids'] and not l['text'].startswith('#') and len(l['text'])>=90]
