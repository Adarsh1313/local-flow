"""Fixes per 100 dictated words for each speech model, and when to retrain."""
from datetime import date

from monitor import Monitor, retrain_due


def test_rates_are_fixes_per_hundred_words_for_each_model(tmp_path):
    m = Monitor(tmp_path / "monitor.jsonl")
    m.dictation("stock", 400)
    m.dictation("stock", 100)
    m.fixes("stock", 10)
    m.dictation("myvoice-2026-12-20", 200)
    m.fixes("myvoice-2026-12-20", 2)
    r = m.rates()
    assert r["stock"] == {"words": 500, "fixes": 10, "per100": 2.0}
    assert r["myvoice-2026-12-20"]["per100"] == 1.0
    assert Monitor(tmp_path / "none.jsonl").rates() == {}


def test_a_model_with_no_words_has_no_rate(tmp_path):
    m = Monitor(tmp_path / "m.jsonl")
    m.fixes("stock", 3)
    assert m.rates()["stock"]["per100"] is None


RATES_OK = {"stock": {"words": 900, "fixes": 18, "per100": 2.0},
            "myvoice-2026-12-01": {"words": 800, "fixes": 8, "per100": 1.0}}


def test_first_run_waits_for_an_hour_of_checked_audio():
    assert not retrain_due(3000, None, date(2026, 12, 5), {}, "stock")[0]
    assert retrain_due(3600, None, date(2026, 12, 5), {}, "stock")[0]


def test_retrain_needs_new_audio_or_a_worse_rate_and_a_month_since_the_last():
    today = date(2026, 12, 20)
    assert not retrain_due(4000, date(2026, 12, 1), today, RATES_OK, "myvoice-2026-12-01")[0]   # too soon
    today = date(2027, 1, 5)
    assert retrain_due(4000, date(2026, 12, 1), today, RATES_OK, "myvoice-2026-12-01")[0]
    assert not retrain_due(100, date(2026, 12, 1), today, RATES_OK, "myvoice-2026-12-01")[0]    # nothing new, no problem
    worse = {"stock": {"words": 900, "fixes": 9, "per100": 1.0},
             "myvoice-2026-12-01": {"words": 800, "fixes": 16, "per100": 2.0}}
    due, why = retrain_due(100, date(2026, 12, 1), today, worse, "myvoice-2026-12-01")
    assert due and "worse" in why


def test_a_noisy_few_words_do_not_count_as_worse():
    few = {"stock": {"words": 900, "fixes": 9, "per100": 1.0}, "m": {"words": 50, "fixes": 5, "per100": 10.0}}
    assert not retrain_due(100, date(2026, 11, 1), date(2027, 1, 5), few, "m")[0]
