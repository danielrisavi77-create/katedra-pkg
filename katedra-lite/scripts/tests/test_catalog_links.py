"""Conservative local catalogue suggestions, never verification."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import catalog_links as links


class CatalogueLinks(unittest.TestCase):
    def setUp(self):
        self.c = dict(provider="openalex",url="https://openalex.org/W123",doi="",
                      title="Ustav i lokalne politike",authors="Ana Čolić; Ivan Novak",
                      year="2020",checkedAt="2026-01-02T03:04:05Z")
        self.s = dict(work="paper.json",id="src-4",status="review",reason="registry_required",
                      title="Ustav i lokalne politike",authors="Čolić, Ana i Novak, Ivan",
                      year="2020",candidates=[self.c])
        self.cached = dict(self.c,work=self.s["work"],id=self.s["id"])

    def suggestions(self, source=None, rows=None):
        caches = {provider:[] for provider in links.FILES}
        for row in rows if rows is not None else [self.cached]:
            caches[row["provider"]].append(row)
        return links.reconcile([source or self.s],caches)

    def test_exact_metadata_and_original_citation_preserved(self):
        [out] = self.suggestions()
        self.assertEqual(self.s["authors"],out["authors"])
        self.assertEqual(self.c["authors"],out["catalogAuthors"])
        self.assertEqual(self.c["checkedAt"],out["checkedAt"])
        self.assertNotIn("verified",out)
        self.assertNotIn("doi",out)

    def test_openaire_id_and_nfc(self):
        row = dict(self.cached,provider="openaire",authors="Ana C\u030colić; Ivan Novak",
                   url="https://explore.openaire.eu/search/publication?articleId=dedup_x::"+"b"*32)
        [out] = self.suggestions(dict(self.s,candidates=[row]),[row])
        self.assertEqual("openaire",out["provider"])

    def test_reject_partial_or_reordered_authors_and_wrong_year(self):
        for changed in [dict(authors=a) for a in (
            "Čolić, A. i Novak, I.", "Čolić, Ana", "Čolić, Ana i dr.",
            "Novak, Ivan i Čolić, Ana", "Colic, Ana i Novak, Ivan",
            "Čolić, Ana i Novak, Ivo")]+[
            dict(year="2021"),dict(year="2020a"),dict(title="Lokalne politike"),
            dict(urlOrDoi="https://example.org"),dict(status="matched"),
            dict(reason="multiple_identities"),dict(candidates=[self.c,self.c])]:
            self.assertFalse(self.suggestions(dict(self.s,**changed)),changed)

    def test_no_trust_in_discovery_labels_or_unrelated_cached_item(self):
        self.c.update(exact=True,authorMatch=1,verified=True)
        for changed in (dict(id="src-5"),dict(work="other.json"),dict(year="2022"),
                        dict(checkedAt="2026-01-05T05:05:05Z"),dict(doi="10.1234/other")):
            self.assertFalse(self.suggestions(rows=[dict(self.cached,**changed)]))
        self.assertFalse(self.suggestions(rows=[]))

    def test_conflicts_in_cache_and_same_url_with_two_editions(self):
        for changed in (dict(year="2019"),dict(authors="Ana Čolić"),
                        dict(url="https://openalex.org/W789",id="src-7"),
                        dict(url="https://openalex.org/W789",title=self.c['title']+": 2. izdanje"),
                        dict(url="https://openlibrary.org/works/OL52W",provider="openlibrary")):
            self.assertFalse(self.suggestions(rows=[self.cached,dict(self.cached,**changed)]))

    def test_forbidden_urls_doi_work_level_and_missing_timestamp(self):
        for changed in (dict(url="https://openalex.org.invalid/W123"),
                        dict(url="https://doi.org/10.1234/item"),dict(doi="10.1234/item"),
                        dict(url="https://openlibrary.org/works/OL52W",provider="openlibrary"),
                        dict(checkedAt="2024-01-01"),dict(checkedAt="")):
            row=dict(self.cached,**changed)
            self.assertFalse(self.suggestions(dict(self.s,candidates=[row]),[row]),changed)


def test_edition_must_match_publisher_and_be_unique():
    from book_editions import edition_link
    hit = dict(provider="openlibrary", exact=True, title="Public opinion in Europe",
               authors="Ana Horvat", year="2020", url="https://openlibrary.org/works/OL1W")
    row = dict(reason="registry_required", candidates=[hit], work="a.json", id="a",
               title=hit["title"], authors="Horvat, Ana", year="2020")
    item = dict(title=hit["title"], works=[{"key":"/works/OL1W"}], publish_date="2020",
                key="/books/OL2M", publishers=["Academic Press"])
    doc = dict(size=1,entries=[item],checkedAt="2026-01-01T00:00:00Z")
    cache = {hit["url"]:doc}
    assert edition_link(row, "Zagreb: Academic Press", cache)["url"].endswith("/OL2M")
    assert not edition_link(row,"Other Publisher",cache)
    doc["size"]=2
    assert not edition_link(row,"Academic Press",cache)
    doc["entries"].append(dict(item,key="/books/OL3M"))
    assert not edition_link(row,"Academic Press",cache)
