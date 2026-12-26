import config
import crawler
import storage
from sources import supermarkets


def test_supplements_merge_without_resetting_scheduled_crawl(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    storage.init()
    queried = []

    def fetch(shop, terms, only_search=False):
        queried.append((shop, terms, only_search))
        return [
            dict(
                name="Rapsöl",
                price=3.95,
                quantity=1,
                unit="l",
                url="https://example.org/p/1",
            )
        ]

    monkeypatch.setattr(supermarkets, "fetch", fetch)
    assert crawler.lookup(["Rapsöl"])["counts"] == {"coop": 1, "migros": 1}
    assert crawler.lookup(["Rapsöl"])["cached"]
    assert sorted(queried) == [("coop", ["Rapsöl"], True), ("migros", ["Rapsöl"], True)]
    assert set(crawler.due()) == set(config.SHOPS)
    assert len(storage.records(days=1, article={"name": "Rapsöl"})) == 2
    assert not storage.records(days=1, article={"name": "Mehl"})
