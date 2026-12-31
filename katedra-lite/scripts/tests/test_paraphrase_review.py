from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from paraphrase_review import paraphrase_reasons, sentence_flags, sentences
from manuscript_audit import hypothesis
from second_read import compare
import semantic_triage as t


def test_context():
    for claim, quote, flag in [
        ('Rad uzrokuje umor.', 'Work is associated with fatigue.', 'causal_overreach'),
        ('Svi su glasali.', 'Most voted.', 'scope_expansion'),
        ('To sigurno vrijedi.', 'That might apply.', 'certainty_shift'),
        ('Nema razlike.', 'There is a difference.', 'polarity_shift'),
        ('Cijene padaju.', 'Prices increased.', 'trend_reversal')]:
        assert paraphrase_reasons(claim,quote)==[flag]
    assert not paraphrase_reasons('Ne samo danas.', 'Not only today.')
    assert not paraphrase_reasons('No postoji učinak.', 'There is an effect.')
    assert '2020. za 30 %' in hypothesis('Raste (2020. za 30 %) (Rose, 2021: 2).',dict(authors='Rose',year=2021))


def test_partial_support_cannot_promote_whole_paragraph():
    claim='Od 2020. broj raste. Potpora je stabilna.'
    parts=sentences(claim)
    assert len(parts)==2
    yes=dict(label='entailment',scores={'entailment':.98})
    quote='Broj raste.'
    row=dict(claim=claim,raw_excerpt=quote,excerpt=quote,excerptHash=t.digest(quote),paragraphHash=t.digest(claim),
             reasons=[],semantic_verified=False,inference=yes,sentenceChecks=[dict(claim=p,inference=yes) for p in parts])
    class Second:
        def assess(self,text,part):
            assert text==quote
            return dict(label='neutral') if part==parts[1] else yes
    compare(dict(independentVerification=False,results=[dict(checks=[row])]),Second())
    profile=dict(version=1, **{k:dict(intercept=-3,weights={}) for k in ('concern','interpretation')})
    result=t.classify(claim,row,profile)
    assert result['label']=='priority_review' and 'partial_paraphrase' in result['flags']
    row['sentenceChecks'].pop()
    assert sentence_flags(row)==['incomplete_paraphrase']
