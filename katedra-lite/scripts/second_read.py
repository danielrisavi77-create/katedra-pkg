"""Re-score the same source spans locally, preserving the first result and all gate flags."""
import argparse
import json
from pathlib import Path
from manuscript_audit import sha


def compare(bundle, model):
    if bundle.get('independentVerification') is not False:
        raise ValueError('expected an offline report')
    for item in bundle['results']:
        for row in item['checks']:
            if row['semantic_verified'] is not False:
                raise ValueError('unexpected approval')
            if not row.get('raw_excerpt') or 'garbled_text' in row['reasons']:
                continue
            if (sha(row['raw_excerpt']) != row['excerptHash']
                    or ' '.join(row['raw_excerpt'].split()) != row['excerpt']):
                raise ValueError('changed quotation')
            row['secondInference'] = model.assess(row['excerpt'],row['claim'])
            for part in row.get('sentenceChecks', []):
                part['secondInference'] = model.assess(row['excerpt'],part['claim'])
            if 'unlocated_search' in row['reasons'] and row.get('searchLead'):
                # Only classify agreement for the same, already selected span.
                # Selecting whichever excerpt scores highest would hide conflicts.
                pair = [row['inference']['label'],row['secondInference']['label']]
                signal = ('check_contradiction' if 'contradiction' in pair
                          else 'both_entail' if pair == ['entailment']*2
                          else 'both_neutral' if pair == ['neutral']*2
                          else 'inconclusive')
                row['searchLead']['dualModelSignal'] = signal
    return bundle


if __name__ == '__main__':
    from local_inference import Inference
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('input','model','output'):
        p.add_argument(name,type=Path)
    opt = p.parse_args()
    result = compare(json.loads(opt.input.read_text(encoding='utf8')),Inference(opt.model))
    with opt.output.open('x',encoding='utf8') as f:
        json.dump(result,f,ensure_ascii=False)
