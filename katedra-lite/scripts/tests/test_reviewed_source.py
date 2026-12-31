import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reviewed_source import reviewed_source


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


source = dict(work="dabar-fpzg-1234", id="src-1", title="Građani i grad", authors="Ivić, Ana",
              year="2018a", urlOrDoi="https://example.org/study", venue="Časopis 1")
text = "Građani   i grad\nIvić, Ana — Časopis 1\n2018."
doc = dict(text=text, url=source["urlOrDoi"], sha256=digest("raw"), textSha256=digest(text))
fields = dict(title=True, author=True, year=True)
receipt = dict(work=source["work"], id="src-1", documentUrl=doc["url"], sha256=doc["sha256"],
               textSha256=doc["textSha256"], status="confirmed", fields=fields,
               sourceHash="03484d1dcce3d11029f79f4495340add811b148e399a2447a6cda75394b0b781",
               anchors=["Građani i grad", "Ivić, Ana — Časopis 1"], locator="str. 1",
               note="Prva stranica navodi autoricu, naslov i godinu izdanja.")


class TestReview(unittest.TestCase):
    def test_decisions(self):
        self.assertEqual(reviewed_source(source, doc, receipt), {"status": "reviewed", "reasons": []})
        for status in ("partial", "conflict"):
            self.assertEqual(reviewed_source(source, doc, dict(receipt, status=status,
                             fields=dict(fields, year=False)))["status"], status)

    def test_scope_and_integrity(self):
        for key in source:
            self.assertEqual(reviewed_source({**source, key: "changed"}, doc, receipt)["status"], "invalid")
        for key in doc:
            self.assertEqual(reviewed_source(source, {**doc, key: doc[key]+" "}, receipt)["status"], "invalid")
        for key in receipt:
            self.assertEqual(reviewed_source(source, doc, {**receipt, key: None})["status"], "invalid")
        for override in (dict(documentUrl="https://example.org/other"), dict(status="reviewed"),
                         dict(fields=dict(fields, year=1)), dict(fields=dict(fields, title=False)),
                         dict(note="kratko"), dict(locator=" ")):
            self.assertEqual(reviewed_source(source, doc, {**receipt, **override})["status"], "invalid")

    def test_anchors(self):
        for other in ("Građani   i grad", "Građani i", "i grad Ivić", "Ivić", "Ivić Ana", "x"*381):
            r = dict(receipt, anchors=["Građani i grad", other])
            self.assertEqual(reviewed_source(source, doc, r)["reasons"], ["invalid_anchors"])

    def test_doi_redirect(self):
        linked = dict(source, urlOrDoi="https://doi.org/10.1000/a")
        scope = [linked[k] for k in ("id", "title", "authors", "year", "urlOrDoi", "venue")] + [""]
        r = dict(receipt, sourceHash=digest(json.dumps(scope, ensure_ascii=False, separators=(",", ":"))))
        self.assertEqual(reviewed_source(linked, doc, r)["status"], "reviewed")
        conflict = dict(doc, metadata={"citation_doi": "10.1000/b"})
        self.assertEqual(reviewed_source(linked, conflict, r)["status"], "conflict")
        self.assertEqual(reviewed_source(linked, dict(doc, url="https://example.org/other"), r)["status"], "invalid")
