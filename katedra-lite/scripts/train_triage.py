"""Fit review priorities on disjoint manuscripts. Never train a production verifier."""
import argparse
import json
from pathlib import Path
from collections import Counter
from semantic_triage import VERSION, LABELS, classify, digest, features, support_features


def samples(bundle, labels):
    works = {w['name']:w for w in bundle['results']}
    seen = set()
    for example in labels:
        name,p,i,y = (example[k] for k in ('name','p','id','label'))
        key=(name,p,i)
        if key in seen or y not in LABELS or p < 1:
            raise ValueError('duplicate label or invalid annotation')
        seen.add(key)
        work=works[name]
        text=work['queue'][p-1]['claim']['text']
        if work['queue'][p-1]['p']!=p or example['paragraphHash']!=digest(text):
            raise ValueError('annotation does not refer to this paragraph')
        row=next((r for r in work['checks'] if (r['p'],r['id'])==(p,i)),None)
        if row and row['paragraphHash']!=digest(text):
            raise ValueError('stale evidence')
        if row and row.get('raw_excerpt') and (
                digest(row['raw_excerpt']) != row.get('excerptHash')
                or ' '.join(row['raw_excerpt'].split()) != row.get('excerpt')):
            raise ValueError('stale extract')
        if not row and i!='uncited':
            if not any(s['id']==i for s in work['identities']):
                raise ValueError('unknown source')
            # An agent found a related source but the parser could not bind a citation.
            # Do not feed the agent's locator, proof, or verdict back as a feature.
            row=dict(claim=text,excerpt='',reasons=['no_binding'])
        yield name,p,i,y,text,row


def fit(rows):
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    vectors=[features(t,r) for _,_,_,_,t,r in rows]
    def head(target, matched=False):
        pairs = [(support_features(v) if matched else v, int(label in target))
                 for v, (_,_,_,label,_,r) in zip(vectors, rows)
                 if not matched or r and r.get('raw_excerpt')]
        labels = [y for _, y in pairs]
        if matched and (labels.count(0)<5 or labels.count(1)<5):
            return None  # not enough pairs to fit the additional ranking
        if len(set(labels))!=2:
            raise ValueError('each training split needs both classes')
        columns=sorted(pairs[0][0])
        x=np.array([[v[c] for c in columns] for v, _ in pairs])
        mean=x.mean(axis=0)
        scale=np.maximum(.05,x.std(axis=0))
        model=LogisticRegression(C=.025,class_weight='balanced',max_iter=500).fit((x-mean)/scale,labels)
        weights=model.coef_[0]/scale
        return dict(intercept=float(model.intercept_[0]-mean@weights),weights=dict(zip(columns,weights.tolist())))
    return dict(version=VERSION, trainingWorks=sorted({r[0] for r in rows}),
                interpretation=head({'interpretation'}),concern=head({'partial','unknown','unsupported'}),
                support=head({'supported'}, matched=True))


def train(bundle,labels):
    rows=list(samples(bundle,labels))
    works=sorted({r[0] for r in rows})
    if len(works)<3:
        raise ValueError('at least three separate manuscripts required')
    folds={}
    tests=[]
    for name in works:
        folds[name]=fit([r for r in rows if r[0]!=name])
        for work,p,i,y,t,r in rows:
            if work!=name:
                continue
            result=classify(t,r,folds[name])
            tests.append(dict(name=name,p=p,id=i,reference=y,matched=bool(r and r.get('raw_excerpt')),
                              first=(r or {}).get('inference',{}).get('label'),
                              second=(r or {}).get('secondInference',{}).get('label'),**result))
    return dict(version=VERSION,trainingWorks=works,heldOut=folds,all=fit(rows)), tests


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('audit','labels','model','results'):
        parser.add_argument(key,type=Path)
    opt=parser.parse_args()
    model,tests=train(json.loads(opt.audit.read_text(encoding="utf-8")),json.loads(opt.labels.read_text(encoding="utf-8")))
    opt.model.write_text(json.dumps(model,indent=2,allow_nan=False), encoding="utf-8")
    opt.results.write_text(json.dumps(tests,indent=2,allow_nan=False), encoding="utf-8")
    print(Counter((s['reference'],s['label']) for s in tests))
