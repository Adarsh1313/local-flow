"""Review queue logic: what to check first, what was decided, how much is verified."""
import numpy as np

from clips import Clips
from review import Reviews, queue, verified_seconds


def make(tmp_path):
    clips = Clips(tmp_path / "training")
    one = clips.save(np.zeros(16000, np.float32), "Plain.", raw="plain")
    fixed = clips.save(np.zeros(32000, np.float32), "Hello.", raw="hello")
    clips.update_text(fixed, "Hello there.")                       # a Fix
    word = clips.save(np.zeros(16000, np.float32), "Ask Claude.", raw="ask claude")
    return clips, one, fixed, word


def test_fixes_come_first_then_dictionary_words_then_the_rest(tmp_path):
    clips, one, fixed, word = make(tmp_path)
    order = queue(clips.entries(), Reviews(tmp_path / "training").verdicts(), {"claude"})
    assert order == [fixed, word, one]


def test_reviewed_and_rejected_clips_leave_the_queue(tmp_path):
    clips, one, fixed, word = make(tmp_path)
    reviews = Reviews(tmp_path / "training")
    reviews.add(fixed, "Hello there.", "accepted")
    reviews.add(word, "", "rejected")
    assert queue(clips.entries(), reviews.verdicts(), set()) == [one]


def test_a_later_verdict_replaces_an_earlier_one(tmp_path):
    clips, one, fixed, word = make(tmp_path)
    reviews = Reviews(tmp_path / "training")
    reviews.add(one, "Plain.", "accepted")
    reviews.add(one, "Plane.", "edited")
    assert reviews.verdicts()[one]["label"] == "Plane."
    assert reviews.verdicts()[one]["status"] == "edited"


def test_clips_with_no_raw_text_wait_for_the_backfill(tmp_path):
    clips = Clips(tmp_path / "training")
    old = clips.save(np.zeros(16000, np.float32), "Old.")
    assert queue(clips.entries(), {}, set()) == []
    assert old in clips.entries()


def test_verified_seconds_counts_accepted_and_edited_only(tmp_path):
    clips, one, fixed, word = make(tmp_path)
    reviews = Reviews(tmp_path / "training")
    reviews.add(one, "Plain.", "accepted")      # 1 s
    reviews.add(fixed, "Hello there.", "edited")  # 2 s
    reviews.add(word, "", "rejected")
    assert verified_seconds(clips, reviews.verdicts()) == 3.0
