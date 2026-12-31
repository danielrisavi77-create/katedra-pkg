"""Blind retrieval control: given an official abstract, rank all bodies without their bibliography, title or abstract.

This tests document selection only. It never certifies author claims or individual references.
"""

import argparse
import json
from pathlib import Path
import re

ROLES = {
    "uvod",
    "teorija",
    "metodologija",
    "analiza",
    "rezultati",
    "rasprava",
    "zakljucak",
}


def windows(ms, n=10):
    text = " ".join(s["text"] for s in ms["sections"] if s["role"] in ROLES)
    words = text.split()
    if len(words) < 250:
        return []
    width = 80
    return [
        " ".join(words[i : i + width])
        for i in (round(k * (len(words) - width) / (n - 1)) for k in range(n))
    ]


def evaluate(records, folder, model):
    entries = {}
    for record in records:
        key = record["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key) or key in entries:
            raise ValueError("unsafe or duplicate ID")
        entries[key] = record
    if len(entries) < 2:
        raise ValueError("need multiple distinct works")
    bodies = {}
    for key in entries:
        data = json.loads((folder / (key + ".json")).read_text(encoding="utf8"))
        vec = [model.vector("passage: " + span) for span in windows(data)]
        bodies[key] = [v for v in vec if v is not None]
    results = []
    for key, record in entries.items():
        abstract = " ".join(record["abstract"].split()[:100])
        q = model.vector("query: " + abstract) if abstract else None
        scores = {}
        if q is not None:
            for work, vec in bodies.items():
                values = sorted([float(v @ q) for v in vec], reverse=True)[:3]
                if values:
                    scores[work] = sum(values) / len(values)
        target = scores.get(key)
        # Exact ties count against the expected document.
        rank = (
            None
            if target is None
            else 1 + sum(v >= target for k, v in scores.items() if k != key)
        )
        results.append(
            dict(
                id=key,
                rank=rank,
                candidates=len(scores),
                best=max(scores, key=scores.get) if scores else None,
                targetScore=target,
                otherScore=max(
                    (v for k, v in scores.items() if k != key), default=None
                ),
            )
        )
    return dict(
        total=len(entries),
        top1=sum(r["rank"] == 1 for r in results),
        top3=sum(bool(r["rank"] and r["rank"] <= 3) for r in results),
        results=results,
    )


if __name__ == "__main__":
    from local_inference import Retriever

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("records", "manuscripts", "model", "out"):
        parser.add_argument(name, type=Path)
    opt = parser.parse_args()
    result = evaluate(
        json.loads(opt.records.read_text(encoding="utf8")),
        opt.manuscripts,
        Retriever(opt.model),
    )
    with opt.out.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2)
    print(result["total"], result["top1"], result["top3"])
