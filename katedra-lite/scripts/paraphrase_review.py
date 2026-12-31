"""Conservative HR/EN warnings. No match is proof of agreement."""
import re
from types import SimpleNamespace

PATTERNS = {
    'cause': re.compile(r'\b(?:uzrokuje|uzrokuju|izaziva\w*|dovodi do|prouzro\w*|causes?|caused|leads? to|results? in)\b', re.I),
    'association': re.compile(r'\b(?:povezan\w*|korel\w*|associat\w*|correlat\w*)\b', re.I),
    'limited': re.compile(r'\b(?:neki|neke|nekim|pojedin[iaeh]|dio|većina|some|most|subset)\b', re.I),
    'universal': re.compile(r'\b(?:svi|svaki|svaka|svakom|uvijek|all|every|always)\b', re.I),
    'qualified': re.compile(r'\b(?:mog\w*|može|možda|vjerojatno|may|might|could|possibly|suggest\w*)\b', re.I),
    'certain': re.compile(r'\b(?:dokazuje|dokazuju|sigurno|nedvojbeno|nužno|proves?|certainly|definitely|must)\b', re.I),
    'negative': re.compile(r'\b(?:ne(?! samo)|nije|nisu|nema\w*|bez|not(?! only)|never|no(?= (?:evidence|effect|difference|change|increase|decrease|association))|without)\b', re.I),
    'up': re.compile(r'\b(?:raste|rastu|poras\w*|poveć\w*|rast|increas\w*|rose|grew)\b', re.I),
    'down': re.compile(r'\b(?:pada|padaju|smanj\w*|opad\w*|pao|pala|pad|decreas\w*|fell|declin\w*)\b', re.I),
}


PARAPHRASE_REASONS = {'causal_overreach', 'scope_expansion', 'certainty_shift', 'polarity_shift', 'trend_reversal'}


def anchors(text):
    """Match the negated concept, not a stray negative word elsewhere in a paragraph."""
    for word in re.findall(r'[a-zčćžšđ]{4,}', text.lower()):
        if word in {'there', 'that', 'nije', 'nisu', 'nema', 'samo', 'nego', 'koji', 'koja', 'koje', 'kako', 'with'}:
            continue
        if word.startswith(('učin', 'učink', 'effect')):
            yield 'effect'
        elif word.startswith(('razlik', 'differen')):
            yield 'difference'
        else:
            yield word[:5]


def same_focus(negative, other):
    vocabulary = set(anchors(other))
    text = ' '.join(negative.split())
    for m in PATTERNS['negative'].finditer(text):
        left = text[:m.start()].split()[-2:]
        right = text[m.end():].split()[:3]
        if m[0].lower() in ('ne', 'bez', 'without', 'not'):
            # These markers typically modify a following predicate or noun.
            left, right = [], right[:1]
        if vocabulary.intersection(anchors(' '.join(left + right))):
            return True
    return False


def signals(text):
    return SimpleNamespace(**{key: bool(pattern.search(text)) for key, pattern in PATTERNS.items()})


def paraphrase_reasons(claim, excerpt):
    if not claim.strip() or not excerpt.strip():
        return []
    a, b = signals(' '.join(claim.split())), signals(' '.join(excerpt.split()))
    flags = []
    if a.cause and b.association and not b.cause:
        flags.append('causal_overreach')
    if a.universal and b.limited and not b.universal:
        flags.append('scope_expansion')
    if a.certain and b.qualified and not a.qualified and not b.certain:
        flags.append('certainty_shift')
    if a.negative != b.negative and (same_focus(claim, excerpt) if a.negative else same_focus(excerpt, claim)):
        flags.append('polarity_shift')
    if (a.up and not a.down and b.down and not b.up) or (a.down and not a.up and b.up and not b.down):
        flags.append('trend_reversal')
    return flags


def sentences(claim):
    # Avoid splitting Croatian ordinal years, initials and decimal numbers.
    return [s.strip() for s in re.split(r'(?<=[a-zčćžšđ][.!?])\s+(?=[A-ZČĆŽŠĐ0-9])|(?<= [.!?])\s+(?=[A-ZČĆŽŠĐ])', claim) if s.strip()]


def sentence_flags(row):
    parts = sentences(row['claim'])
    if len(parts) < 2:
        return []
    checks = row.get('sentenceChecks', [])
    if parts != [c['claim'] for c in checks]:
        return ['incomplete_paraphrase']
    supported = [all(c.get(k, {}).get('label') == 'entailment' for k in ('inference', 'secondInference'))
                 for c in checks]
    if all(supported):
        return []
    return ['partial_paraphrase' if any(supported) else 'incomplete_paraphrase']
