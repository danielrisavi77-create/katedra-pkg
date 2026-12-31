import json
from pathlib import Path
import sys
from urllib.error import HTTPError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import book_editions as be

timestamp = "2026-03-16T00:00:00Z"
original = dict(authors="Horvat, Ana", title="Javne politike: Komparativna studija",
                year="2020", venue="Zagreb: Akademska naklada.")
row = dict(work="work.json", id="src-1", original=original, status="review")
candidate = dict(work=row["work"], id=row["id"], title="Javne politike", authors="Ana Horvat",
                 provider="openlibrary", year="2020", url="https://openlibrary.org/works/OL1W",
                 checkedAt=timestamp, doi="")
item = dict(title="Javne politike", subtitle="Komparativna studija", works=[{"key": "/works/OL1W"}],
            publishers=["Akademska naklada"], publish_date="2020", key="/books/OL10M")
data = dict(entries=[item], size=1, checkedAt=timestamp)


def test_combined_title_and_scoped_multiple_works():
    second = dict(candidate, url="https://openlibrary.org/works/OL2W")
    other = dict(item, works=[{"key": "/works/OL2W"}], publishers=["Other Publisher"], key="/books/OL2M")
    cache = {candidate["url"]: data, second["url"]: dict(data, entries=[other])}
    link, detail = be.book_result(row, [candidate, second], cache)
    assert link["original"] == original and link["catalogTitle"] == original["title"]
    assert link["url"] == "https://openlibrary.org/books/OL10M"
    assert detail["candidateEditions"] == 2 and "verified" not in link
    other["publishers"] = item["publishers"]
    assert be.book_result(row, [candidate, second], cache)[1]["reason"] == "multiple_editions"
    del cache[second["url"]]
    assert be.book_result(row, [candidate, second], cache)[1]["reason"] == "incomplete_edition_lists"


@pytest.mark.parametrize("changes", [
    dict(publish_date="2019"), dict(publish_date="2019, 2020"), dict(subtitle="Druga studija"),
    dict(publishers=["Naklada"]), dict(publishers=["Akademska"]), dict(works=[{"key": "/works/OL2W"}]),
    dict(key="/books/OL10M?x=1"),
])
def test_wrong_edition_is_only_a_lead(changes):
    cache = {candidate["url"]: dict(data, entries=[dict(item, **changes)])}
    assert be.book_result(row, [candidate], cache)[0] is None


@pytest.mark.parametrize("changes", [
    dict(authors="A. Horvat"), dict(authors="Ana Horvat; Ivan Kovač"), dict(year="2021"),
    dict(checkedAt="bad"), dict(doi="10.1000/a"), dict(url="https://openlibrary.org.evil/works/OL1W")
])
def test_work_label_cannot_override_evidence(changes):
    hit = dict(candidate, **changes)
    assert be.book_result(row, [hit], {hit["url"]: data})[0] is None


def test_offline_review_export_and_scoping(tmp_path):
    (tmp_path/"editions.json").write_text(json.dumps({candidate["url"]: data}), encoding="utf-8")
    out = tmp_path/"books.json"
    assert not be.reconcile_books([row], [dict(candidate, work="other.json")], tmp_path, out, True)
    assert json.loads((tmp_path/"books-review.json").read_text(encoding="utf-8"))[0]["reason"] == "no_book_candidates"
    assert not be.reconcile_books([row], [dict(candidate, authors="Ivo Horvat")], tmp_path, out, True)
    review = json.loads((tmp_path/"books-review.json").read_text(encoding="utf-8"))[0]
    assert review["suggestions"][0]["yearMatch"] and not review["suggestions"][0]["authorMatch"]
    with pytest.raises(ValueError):
        be.reconcile_books([row, row], [candidate], tmp_path, out, True)


def test_quota_persists_and_no_arbitrary_addresses(tmp_path, monkeypatch):
    attempted = []

    class Limit:
        def open(self, request, timeout):
            attempted.append(request.full_url)
            raise HTTPError(request.full_url, 429, "Too many requests", {"Retry-After": "240"}, None)

    monkeypatch.setattr(be, "build_opener", lambda *_: Limit())
    monkeypatch.setattr(be.time, "sleep", lambda _: None)
    batch = [dict(candidates=[candidate, dict(candidate, url="https://openlibrary.org/works/OL2W"),
                             dict(candidate, url="https://a.example/works/OL0W")])]
    for _ in range(2):
        be.collect(batch, tmp_path, include_review=True)
    assert attempted == [candidate["url"]+"/editions.json?limit=100"]
    assert json.loads((tmp_path/"limits.json").read_text(encoding="utf-8"))["until"] > be.time.time()+200


def test_publisher_in_quotes_needs_complete_field():
    assert be.publisher_match('"Alinea"', "Zagreb: Alinea.")
    assert not be.publisher_match('"Alinea"', "Zagreb: Nova Alinea.")
