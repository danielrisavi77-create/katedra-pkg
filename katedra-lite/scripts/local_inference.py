"""Optional local entailment triage. No network, no approval, no generated quotations."""
import json
from pathlib import Path


class Inference:
    def __init__(self, path):
        import numpy as np
        import onnxruntime as rt
        from tokenizers import Tokenizer
        self.np = np
        base = Path(path)
        labels = json.loads((base/'config.json').read_text(encoding="utf-8"))['id2label']
        self.labels = [labels[str(i)].lower() for i in range(3)]
        if set(self.labels) != {'entailment', 'neutral', 'contradiction'}:
            raise ValueError('Unknown inference labels')
        self.tok = Tokenizer.from_file(str(base/'tokenizer.json'))
        opt = rt.SessionOptions()
        opt.intra_op_num_threads = 2
        opt.inter_op_num_threads = 1
        self.model = rt.InferenceSession(str(base/'model_quantized.onnx'), opt,
                                         providers=['CPUExecutionProvider'])

    def assess(self, passage, claim):
        if not claim.strip() or not passage.strip():
            return {'label': 'no_pair'}
        np = self.np
        tokens = self.tok.encode(passage, claim)
        if len(tokens.ids) > 512:
            return {'label': 'too_long'}
        data = {x.name: np.array([getattr(tokens, {'input_ids':'ids', 'attention_mask':'attention_mask',
                'token_type_ids':'type_ids'}[x.name])], dtype=np.int64) for x in self.model.get_inputs()}
        logits = self.model.run(None, data)[0][0]
        if len(logits) != 3 or not np.isfinite(logits).all():
            raise ValueError('Invalid inference result')
        scores = np.exp(logits - max(logits))
        scores /= scores.sum()
        i = int(np.argmax(scores))
        return dict(label=self.labels[i] if scores[i]>=0.80 else 'uncertain',
                    scores={k:round(float(v),5) for k,v in zip(self.labels,scores)})


class Retriever:
    """Rank sentences exclusively inside the already located view, preserving verbatim slices."""
    def __init__(self, path):
        import numpy as np
        import onnxruntime as rt
        from tokenizers import Tokenizer
        self.np = np
        base = Path(path)
        self.tok = Tokenizer.from_file(str(base/'tokenizer.json'))
        opt = rt.SessionOptions()
        opt.intra_op_num_threads = 2
        opt.inter_op_num_threads = 1
        self.model = rt.InferenceSession(str(base/'model_quantized.onnx'), opt,
                                         providers=['CPUExecutionProvider'])
        self.cache = {}

    def vector(self, text):
        np = self.np
        if text in self.cache:
            return self.cache[text]
        tok = self.tok.encode(text)
        if len(tok.ids) > 512:
            return None
        inputs = {k:np.array([v],dtype=np.int64) for k,v in
                  [('input_ids',tok.ids), ('attention_mask',tok.attention_mask), ('token_type_ids',tok.type_ids)]}
        pooled = self.model.run(['last_hidden_state'], inputs)[0][0].mean(axis=0)
        norm = np.linalg.norm(pooled)
        if not np.isfinite(norm) or norm == 0:
            raise ValueError('Invalid embedding')
        if len(self.cache) >= 16000:
            self.cache.clear()
        self.cache[text] = pooled/norm
        return self.cache[text]

    def select(self, claim, sections, fallback, limit=26):
        import re
        query = self.vector('query: '+claim)
        if query is None:
            return fallback, None
        candidates = {}
        for section in sections:
            if len(section) > 18000:
                continue
            for sentence in re.split(r'(?<=[.!?])\s+(?=[A-ZČĆĐŠŽÜÖÄÁÉ])|\n\s*\n',section):
                span = sentence.strip()
                compact = ' '.join(span.split())
                if 48 <= len(compact) <= 460:
                    candidates.setdefault(compact,span)
        # Bound local cost and include candidates across the full range of the locator.
        keys = list(candidates)
        if len(keys) > limit:
            keys = [keys[round(i*(len(keys)-1)/(limit-1))] for i in range(limit)]
        best, selected = -2, fallback
        for key in keys:
            v = self.vector('passage: '+key)
            if v is not None and float(query @ v) > best:
                best, selected = float(query @ v), candidates[key]
        return selected, round(best,5) if best > -2 else None
