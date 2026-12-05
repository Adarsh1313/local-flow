import speechui as s


def test_progress():
    assert s.progress(1440)["big"] == "0.4 h"
    assert s.progress(1440)["fraction"] == 0.4 and not s.progress(1440)["ready"]
    p = s.progress(5000)
    assert p["ready"] and p["caption"] == "Ready to train" and p["fraction"] == 1.0


def test_older_clips():
    assert s.older_clips(0) is None
    assert s.older_clips(1001) == {"text": "1,001 older clips need a quick re-listen first", "button": "Prepare"}
    assert s.older_clips(1)["text"].startswith("1 older clip needs")
    assert s.older_clips(5, (412, 1001)) == {"text": "412 of 1,001", "button": None}


def test_tags_fix_beats_dictionary():
    assert s.clip_tags({"fixed": True, "text": "hello"}, ["hello"]) == "You fixed this"
    assert s.clip_tags({"text": "Ask Jarvis."}, ["jarvis"]) == "Has a Dictionary word"
    assert s.clip_tags({"text": "plain"}, ["jarvis"]) == ""


def test_verdict():
    assert s.verdict("hello  world", "hello world") == ("accepted", "hello world")
    assert s.verdict("hello world", "Hello world.") == ("edited", "Hello world.")
    assert s.verdict("hello", "  \n ") is None


def test_prep_row():
    assert s.prep_row(100)[0] is False and "0.0 h" in s.prep_row(100)[1]
    assert s.prep_row(3600) == (True, "")
    assert s.prep_row(9999, running=True) == (False, "Cutting clips…")


def test_retrain_line():
    assert s.retrain_line(True, "1.2 h of newly checked audio", 4300).startswith("Time to train again: 1.2 h")
    assert s.retrain_line(False, "not enough new checked audio", 1800) == \
        "Not yet: needs 1 h of new checked audio (0.5 h so far)"
    assert s.retrain_line(False, "less than a month since the last training", 0) == \
        "Not yet: less than a month since the last training"


def test_gate_rows_and_refused():
    rows = s.gate_rows({"gates": {"wer": {"status": "pass", "detail": "-14%"},
                                  "speed": {"status": "fail", "detail": "130%"}}})
    assert rows == [("wer", "-14%", True), ("speed", "130%", False)]
    assert s.refused_rows("not imported, failed on Colab: wer, recall") == \
        [("wer", "", False), ("recall", "", False)]
    assert s.refused_rows("not imported, failed: speed (130%); wer (x)") == \
        [("speed (130%)", "", False), ("wer (x)", "", False)]
    assert s.refused_rows("not imported: missing vocab.txt") == [("not imported: missing vocab.txt", "", False)]


def test_speech_model():
    none = s.speech_model([], "stock")
    assert not none["enabled"] and none["caption"] == "No trained model yet" and none["value"] == "stock"
    models = [("myvoice-2026-12-20", "My voice (2026-12-20)")]
    on = s.speech_model(models, "myvoice-2026-12-20")
    assert on["enabled"] and on["value"] == "custom" and on["caption"] == "Trained 20 Dec 2026"
    assert s.speech_model(models, "stock")["value"] == "stock"
    # a setting that points at a model that is gone shows Stock, and picks the newest on request
    gone = s.speech_model(models, "myvoice-2026-01-01")
    assert gone["value"] == "stock" and gone["folder"] == "myvoice-2026-12-20"


def test_stats_rows_hidden_until_100_words():
    rates = {"stock-id": {"words": 99, "fixes": 5, "per100": 5.05}}
    assert s.stats_rows(rates, "stock-id", None) == []
    rates["stock-id"] = {"words": 400, "fixes": 8, "per100": 2.0}
    rates["mine"] = {"words": 120, "fixes": 2, "per100": 1.0}
    rows = s.stats_rows(rates, "stock-id", "mine")
    assert rows == [("Stock", 2.0, 1.0, "stock"), ("My voice", 1.0, 0.5, "mine")]
    rates["mine"]["words"] = 50
    assert [r[0] for r in s.stats_rows(rates, "stock-id", "mine")] == ["Stock"]


# ---- ReviewState

import numpy as np
import clips as clipmod
import review as reviewmod


def _state(tmp_path, n=3):
    c = clipmod.Clips(tmp_path)
    for i in range(n):
        c.save(np.zeros(16000, dtype=np.float32), f"text {i}", raw=f"raw {i}")
    return s.ReviewState(c, reviewmod.Reviews(tmp_path), lambda: []), c


def test_state_queue_record_and_hours(tmp_path):
    st, c = _state(tmp_path)
    assert st.sync() and st.waiting == 3 and st.checked == 0
    name, entry, secs = st.current()
    assert entry["raw"] == "raw 0" and secs == 1.0
    st.record(name, "accepted", "raw 0")
    assert st.waiting == 2 and st.checked == 1.0
    n2 = st.current()[0]
    st.record(n2, "rejected")
    assert st.checked == 1.0 and st.waiting == 1
    assert not st.sync()        # our own writes do not trigger a reload
    fresh = s.ReviewState(c, reviewmod.Reviews(tmp_path), lambda: [])
    fresh.sync()
    assert fresh.waiting == 1 and fresh.checked == 1.0


def test_state_skip_goes_to_end_and_new_clips_append(tmp_path):
    st, c = _state(tmp_path)
    st.sync()
    first = st.current()[0]
    st.skip()
    assert st.queue[-1] == first
    order = list(st.queue)
    c.save(np.zeros(16000, dtype=np.float32), "new", raw="new raw")
    assert st.sync()
    assert st.queue[:3] == order and st.waiting == 4


def test_state_counts_clips_without_raw(tmp_path):
    st, c = _state(tmp_path, 1)
    c.save(np.zeros(16000, dtype=np.float32), "old style")      # no raw text
    st.sync()
    assert st.missing == 1 and st.waiting == 1


def test_state_drops_unreadable_clip(tmp_path):
    st, c = _state(tmp_path, 2)
    st.sync()
    (tmp_path / st.queue[0]).unlink()
    assert st.current()[0] == st.queue[0] and st.waiting == 1
    st.record(st.current()[0], "accepted", "x")
    assert st.current() is None


def test_retrain_status_first_run_needs_an_hour(tmp_path):
    from datetime import date

    class Fake:
        def seconds(self, name):
            return 1800

    one = {"a.wav": {"at": "2026-12-01T10:00:00", "status": "accepted"}}
    two = {**one, "b.wav": {"at": "2026-12-02T10:00:00", "status": "edited"},
           "c.wav": {"at": "2026-12-02T10:00:00", "status": "rejected"}}
    new, due, why = s.retrain_status(Fake(), one, tmp_path, {}, "stock", date(2026, 12, 5), "stock-id")
    assert (new, due) == (1800, False) and "not enough" in why
    new, due, why = s.retrain_status(Fake(), two, tmp_path, {}, "stock", date(2026, 12, 5), "stock-id")
    assert (new, due) == (3600, True)
