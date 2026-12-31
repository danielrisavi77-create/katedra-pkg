"""No network access; discovery results are candidates, never a match verdict."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discover_crossref as cr


def source(sid="src-1", **changes):
    return {"id": sid, "title": "Čitanje & izvori", "authors": "Ivan Ivić",
            "year": "2021b", "urlOrDoi": "", **changes}


class Discovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.out = self.folder / "result"
        self.item = {"DOI": "10.1234/Article", "title": ["Original title"],
                     "author": [{"given": "Mary", "family": "Smith"}, {"name": "Council"}],
                     "issued": {"date-parts": [[2021, 4]]}}

    def manuscripts(self, sources):
        cr.save(self.folder / "work.json", {"sources": sources, "text": "PRIVATE"})

    def test_only_bibliographic_fields(self):
        u = urlsplit(cr.query(source(venue="SECRET", note="PRIVATE")))
        self.assertEqual((u.scheme, u.netloc, u.path), ("https", "api.crossref.org", "/works"))
        self.assertEqual(parse_qs(u.query), {"query.author": ["Ivan Ivić"],
                         "query.bibliographic": ["2021"], "rows": ["3"],
                         "query.title": ["Čitanje & izvori"]})
        self.assertIsNone(cr.query(source(year="2021-22")))
        self.assertIsNone(cr.query(source(title="  ")))
        self.assertNotIn("query.author", cr.query(source(authors="")))

    @patch.object(cr, "build_opener")
    def test_roundtrip_and_cache(self, opener):
        self.manuscripts([source(), source("src-2"), source("src-3", urlOrDoi="doi:10.1234/a"),
                          source("src-4", title=""), source("src-5", url="https://example.org"),
                          source("src-6", doi="10.1234/Article")])
        data = {"status": "ok", "message": {"items": [self.item] * 4}}
        response = io.BytesIO(json.dumps(data).encode())
        response.status = 200
        opener.return_value.open.return_value = response
        cr.run(self.folder, self.out)
        rows = cr.read(self.out / "crossref.json")
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0], dict(title="Original title", authors="Mary Smith; Council",
                         year="2021", url="https://doi.org/10.1234/Article", doi="10.1234/Article",
                         provider="crossref", checkedAt=rows[0]["checkedAt"], raw=self.item,
                         work="work.json", id="src-1"))
        self.assertEqual(rows[-1]["id"], "src-2")
        self.assertEqual([x["status"] for x in cr.read(self.out / "crossref-log.json")],
                         ["fetched", "cached", "missing_title_or_year"])
        cr.run(self.folder, self.out)
        self.assertEqual(rows, cr.read(self.out / "crossref.json"))
        opener.return_value.open.assert_called_once()

    @patch.object(cr, "fetch")
    def test_throttle_persists_and_no_further_requests(self, fetch):
        self.manuscripts([source(), source("src-2", title="Another")])
        fetch.side_effect = HTTPError(cr.API, 429, "slow down", {"Retry-After": "600"}, None)
        before = cr.time.time()
        cr.run(self.folder, self.out)
        a, b = cr.read(self.out / "crossref-log.json")
        self.assertEqual(a["reason"], 429)
        self.assertGreaterEqual(a["retryAfter"], before + 600)
        self.assertEqual(b["status"], "deferred")
        cr.run(self.folder, self.out)
        fetch.assert_called_once()
        self.assertEqual(cr.read(self.out / "crossref.json"), [])
        self.assertEqual(cr.read(self.out / "crossref-log.json")[0]["errors"][0]["reason"], 429)
        pause = cr.read(self.out / "crossref-cache" / "retry-after.json")
        self.assertGreater(pause["interval"], 2)

    @patch.object(cr, "fetch")
    def test_offline_and_empty_results(self, fetch):
        self.manuscripts([source()])
        cr.run(self.folder, self.out, offline=True)
        fetch.assert_not_called()
        fetch.return_value = {"items": [], "checkedAt": cr.now()}
        cr.run(self.folder, self.out)
        cr.run(self.folder, self.out)
        fetch.assert_called_once()
        self.assertEqual(cr.read(self.out / "crossref-log.json")[0]["count"], 0)

    def test_invalid_doi_and_unknown_date(self):
        self.assertIsNone(cr.candidate({"DOI": "https://example.com"}, "", "", ""))
        self.assertEqual(cr.candidate({"DOI": "10.9999/x"}, "", "", "")["year"], "")
        self.assertIsNone(cr.NoRedirect().redirect_request(None, None, 301, None, {}, "http://example.com"))


if __name__ == "__main__":
    unittest.main()
