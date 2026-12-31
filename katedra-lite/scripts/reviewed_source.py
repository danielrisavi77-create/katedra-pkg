"""Validate trusted offline bibliographic review receipts, never manuscript self-attestations.

The caller supplies the expected work on the source, and a byte-pinned snapshot.
These checks bind the operator's decision to a source version and extracted text.
They do not authenticate the reviewer or approve any claim in the manuscript.
"""
from __future__ import annotations

import hashlib
import json
import re


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalized(text):
    # Match the whitespace class of JS (not additional C0 separators).
    return re.sub(r"[\t-\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+",
                  " ", text).strip(" ") if isinstance(text, str) else ""


def _doi(value):
    if not isinstance(value, str):
        return ""
    match = re.fullmatch(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)", value, re.I)
    return match[1].lower() if match else ""


def _valid_anchors(anchors, text):
    if not isinstance(anchors, list) or not 2 <= len(anchors) <= 5:
        return False
    values = [_normalized(anchor) for anchor in anchors]
    if any(not 8 <= len(x) <= 380 or not any(c.isalpha() for c in x) for x in values):
        return False
    # Two snippets cut from the same place are not two independent anchors.
    body = _normalized(text)
    occupied = []
    for value in sorted(values, key=len, reverse=True):
        if any(value in other for _, _, other in occupied):
            return False
        start = body.find(value)
        while start >= 0 and any(start < end and start+len(value) > pos for pos, end, _ in occupied):
            start = body.find(value, start+1)
        if start < 0:
            return False
        occupied.append((start, start+len(value), value))
    return True


def reviewed_source(source, doc, receipt):
    """Return reviewed, partial, conflict or invalid. Invalid input always takes precedence."""
    def invalid(reason):
        return {"status": "invalid", "reasons": [reason]}

    if not all(isinstance(obj, dict) for obj in (source, doc, receipt)):
        return invalid("missing_input")
    if any(not _normalized(source.get(k)) for k in ("work", "id", "title", "authors", "urlOrDoi")):
        return invalid("missing_source_field")
    year = source.get("year")
    if not (_normalized(year) or type(year) is int and 1000 <= year <= 2999):
        return invalid("missing_source_field")
    if any(source.get(k) is not None and not isinstance(source[k], str) for k in ("venue", "doi")):
        return invalid("invalid_source_field")
    if source["work"] != receipt.get("work") or source["id"] != receipt.get("id"):
        return invalid("scope_mismatch")
    url = doc.get("url")
    if (not isinstance(url, str) or not re.fullmatch(r"https?://[^/\s@]+(?:[/?#]\S*)?", url)
            or receipt.get("documentUrl") != url):
        return invalid("document_url_mismatch")
    text = doc.get("text")
    if not isinstance(text, str) or not text.strip():
        return invalid("missing_text")
    for key in ("sha256", "textSha256", "sourceHash"):
        value = receipt.get(key)
        if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{64}", value):
            return invalid("invalid_hash")
        if key != "sourceHash" and value != doc.get(key):
            return invalid("document_hash_mismatch")
    scope = [source["id"], source["title"], source["authors"], str(year), source["urlOrDoi"],
             source.get("venue") or "", source.get("doi") or ""]
    try:
        if _digest(text) != receipt["textSha256"]:
            return invalid("text_hash_mismatch")
        if _digest(json.dumps(scope, ensure_ascii=False, separators=(",", ":"))) != receipt["sourceHash"]:
            return invalid("source_hash_mismatch")
    except UnicodeError:
        return invalid("invalid_text")
    if receipt.get("status") not in ("confirmed", "partial", "conflict"):
        return invalid("invalid_status")
    fields = receipt.get("fields")
    if (not isinstance(fields, dict) or set(fields) != {"title", "author", "year"}
            or any(type(v) is not bool for v in fields.values())):
        return invalid("invalid_fields")
    if receipt["status"] == "confirmed" and not all(fields.values()):
        return invalid("inconsistent_fields")
    if len(_normalized(receipt.get("note"))) < 20 or not _normalized(receipt.get("locator")):
        return invalid("missing_review_detail")
    if not _valid_anchors(receipt.get("anchors"), text):
        return invalid("invalid_anchors")

    linked = _doi(source["urlOrDoi"])
    direct = _doi(source.get("doi"))
    if source.get("doi") and not direct:
        return invalid("invalid_doi")
    if not linked and source["urlOrDoi"] != url:
        return invalid("source_url_mismatch")
    metadata = doc.get("metadata") if doc.get("metadata") is not None else {}
    if not isinstance(metadata, dict):
        return invalid("invalid_metadata")
    identifiers = {linked, direct, _doi(url)}
    for key in ("citation_doi", "prism.doi", "doi"):
        identifiers.update(_doi(v.strip()) for v in str(metadata.get(key, "")).split("; "))
    if len(identifiers - {""}) > 1:
        return {"status": "conflict", "reasons": ["doi_conflict"]}
    if receipt["status"] == "conflict":
        return {"status": "conflict", "reasons": ["review_conflict"]}
    if receipt["status"] == "partial":
        missing = [k for k in ("title", "author", "year") if not fields[k]]
        return {"status": "partial", "reasons": ["partial_review", *missing]}
    return {"status": "reviewed", "reasons": []}
