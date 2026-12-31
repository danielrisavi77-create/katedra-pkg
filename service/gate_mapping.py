"""gate.json (katedra-lite gate.py) -> VerificationResultV1 (Katedra app lib/agents/contracts.ts).

Pravila preslikavanja (prolaz 3, §2):
  sažetak.blokira prazan i nepokrenuto prazan          -> verified
  blokirajući korak u stanju nalaz, attempt < max      -> needs_revision
  blokirajući korak u stanju nalaz, attempt >= max     -> blocked
  blokirajući korak u stanju pukao                     -> failed
  preskočeno (nema ulaza) blokirajuće                  -> blocked s issue code gate_step_skipped
Nikad tiho: svaki korak koji nije ok ide u issues, i savjetni.
Tekst rada u issues ne ide: message je naziv koraka + prvi redak izlaza skraćen na 200 znakova
i očišćen od redaka koji izgledaju kao citat iz rada (duži od 120 znakova).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CONTRACT = json.loads(Path(__file__).with_name("gate-contract.json").read_text(encoding="utf-8"))

MAX_ATTEMPTS = 3


def _kratko(izlaz: Any, limit: int = 240) -> str:
    """Do tri retka koji nose nalaz (❌ ✗ ⚠ →), inače prvi smisleni redak. Bez dugih redaka (citat iz rada)."""
    if not izlaz:
        return ""
    text = izlaz if isinstance(izlaz, str) else str(izlaz)
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and len(ln) <= 120 and not ln.startswith(("{", "[")) and any(c.isalpha() for c in ln)]
    nalazi = [ln for ln in lines if ln[:2].strip() in ("❌", "✗", "⚠", "⚠️", "→", "💥")]
    picked = nalazi[:3] if nalazi else lines[:1]
    return " · ".join(picked)[:limit]


def _valid(gate: Any, phase: str, exit_code: int | None) -> bool:
    if (not isinstance(gate, dict) or type(gate.get("schemaVersion")) is not int
            or gate["schemaVersion"] != CONTRACT["schemaVersion"] or gate.get("faza") != phase):
        return False
    expected = CONTRACT["phases"].get(phase)
    steps, summary = gate.get("koraci"), gate.get("sazetak")
    if not expected or not isinstance(steps, list) or not isinstance(summary, dict) or len(steps) != len(expected):
        return False
    counts = dict.fromkeys(("ok", "nalaz", "preskoceno", "pukao"), 0)
    failed, skipped, excluded, na = [], [], {}, []
    for (name, blocking), step in zip(expected.items(), steps):
        if (not isinstance(step, dict) or step.get("korak") != name or step.get("blokira") is not blocking
                or not isinstance(step.get("naziv"), str) or not step["naziv"].strip()):
            return False
        state = step.get("stanje")
        if name in CONTRACT["excluded"]:
            if state != "iskljuceno" or not step.get("razlog"):
                return False
            excluded[name] = step["razlog"]
        elif state == "neprimjenjivo":
            na.append(name)
        elif isinstance(state, str) and state in counts:
            counts[state] += 1
            if blocking and state == "preskoceno":
                skipped.append(name)
            if blocking and state in ("nalaz", "pukao"):
                failed.append(name)
        else:
            return False
    # I kad su sve provjere označene neprimjenjivima, za pozitivan ishod
    # mora postojati barem jedna uspješno izvršena obvezna provjera.
    if not (failed or skipped or any(s["blokira"] and s["stanje"] == "ok" for s in steps)):
        return False
    checks = {"blokira": failed, "nepokrenuto": skipped, "iskljuceno": excluded,
              "neprimjenjivo": na, "preskok_dopusten": {}}
    return (all(type(summary.get(k)) is int and summary[k] == v for k, v in counts.items())
            and all(summary.get(k) == v for k, v in checks.items())
            and (exit_code is None or exit_code == int(bool(failed or skipped))))


def map_gate(gate: dict[str, Any], attempt: int = 1, *, phase: str | None = None,
             exit_code: int | None = None) -> dict[str, Any]:
    phase = phase or (gate.get("faza") if isinstance(gate, dict) else None)
    if not isinstance(phase, str) or not _valid(gate, phase, exit_code):
        return {"status": "failed", "issues": [{"code": "verifier_error", "step": "gate",
                "blocking": True, "message": "Izvještaj provjere je nepotpun ili nedosljedan."}],
                "gate": {"faza": phase, "prolaz": False, "koraci": [], "sazetak": {}}}
    koraci, saz = gate["koraci"], gate["sazetak"]
    issues: list[dict[str, Any]] = []
    for k in koraci:
        st = k.get("stanje")
        if st == "ok":
            continue
        code = {"nalaz": "gate_finding", "pukao": "gate_step_failed", "preskoceno": "gate_step_skipped",
                "neprimjenjivo": "gate_step_not_applicable", "planirano": "gate_step_planned",
                "iskljuceno": "gate_step_excluded"}.get(st, "gate_finding")
        allowed = k.get("korak") in (saz.get("preskok_dopusten") or {})
        issues.append({
            "code": code,
            "step": k.get("korak"),
            "message": f"{k.get('naziv')}: {_kratko(k.get('izlaz') or k.get('razlog') or k.get('greska'))}".strip(": "),
            "blocking": bool(k.get("blokira")) and st not in ("iskljuceno", "neprimjenjivo") and not (st == "preskoceno" and allowed),
        })
    blocking_findings = [k for k in koraci if k.get("blokira") and k.get("stanje") == "nalaz"]
    blocking_failed = [k for k in koraci if k.get("blokira") and k.get("stanje") == "pukao"]
    blocking_skipped = [k for k in koraci if k.get("blokira") and k.get("stanje") == "preskoceno"
                        and k.get("korak") not in (saz.get("preskok_dopusten") or {})]
    if blocking_failed:
        status = "failed"
    elif blocking_skipped:
        status = "blocked"
    elif blocking_findings:
        status = "needs_revision" if attempt < MAX_ATTEMPTS else "blocked"
    else:
        status = "verified"
    return {
        "status": status,
        "issues": issues,
        "gate": {
            "schemaVersion": gate["schemaVersion"], "faza": gate.get("faza"),
            "prolaz": status == "verified",
            "koraci": [{"korak": k.get("korak"), "naziv": k.get("naziv"), "stanje": k.get("stanje"), "blokira": bool(k.get("blokira"))} for k in koraci],
            "sazetak": {kk: saz.get(kk) for kk in ("ok", "nalaz", "preskoceno", "pukao", "blokira", "nepokrenuto", "iskljuceno")},
        },
    }
