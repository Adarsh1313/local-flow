"""Turning checked clips into NeMo training data: labels, segments, day split, manifests."""
import json
import zipfile

import numpy as np

import dataprep
from clips import Clips
from dataprep import RATE, normalise_label
from review import Reviews


# ------------------------------------------------------------------ labels

def test_labels_lose_bullets_dollars_fillers_and_repeats():
    assert normalise_label("- Buy milk\n- Buy eggs") == "Buy milk Buy eggs"
    assert normalise_label("It costs $5.") == "It costs 5."
    assert normalise_label("Um, I think, uh, that that works.") == "I think, that works."
    assert normalise_label("He said “no” — it’s fine.") == "He said \"no\" it's fine."
    assert normalise_label("  Many   spaces ,here .  ") == "Many spaces, here."


def test_a_label_of_only_filler_becomes_empty():
    assert normalise_label("Um, uh.") == ""


# ---------------------------------------------------------------- segments

def tone(seconds, amp):
    return np.full(int(seconds * RATE), amp, np.float32)


def three_blocks():
    quiet = lambda s: np.zeros(int(s * RATE), np.float32)
    return np.concatenate([tone(12, .1), quiet(2), tone(12, .2), quiet(2), tone(12, .3)])


def fake_transcribe(raws):
    return lambda a: raws[int(round(float(np.abs(a).max()) / .1))]


def test_cuts_land_in_the_silences_and_stay_under_the_limit():
    cuts = dataprep.cut_points(three_blocks())
    assert len(cuts) == 3 and all((e - s) / RATE <= 16 for s, e in cuts)
    assert cuts[0][1] == cuts[1][0] and abs(cuts[0][1] / RATE - 13) < 0.1
    assert cuts[-1][1] == len(three_blocks())


def test_a_short_clip_is_kept_whole():
    out, dropped = dataprep.split_clip(tone(5, .1), "Hello there.", lambda a: 1 / 0)
    assert out == [{"start": 0, "end": 5 * RATE, "text": "Hello there."}] and dropped == 0


def test_a_clip_that_is_too_short_is_dropped():
    assert dataprep.split_clip(tone(.3, .1), "Hi.", None) == ([], 1)


def test_a_long_clip_splits_its_label_where_the_words_line_up():
    raws = {1: "one two three", 2: "four five six", 3: "seven eight nine"}
    out, dropped = dataprep.split_clip(three_blocks(), "One two three. Four five six. Seven eight nine.",
                                       fake_transcribe(raws))
    assert [o["text"] for o in out] == ["One two three.", "Four five six.", "Seven eight nine."]
    assert dropped == 0


def test_a_correction_at_the_cut_still_splits_when_the_neighbours_match():
    raws = {1: "one tu three", 2: "four five six", 3: "seven eight nine"}
    out, _ = dataprep.split_clip(three_blocks(), "One two three. Four five six. Seven eight nine.",
                                 fake_transcribe(raws))
    assert out[0]["text"].startswith("One two")      # the fixed word stays with its clip


def test_a_cut_that_cannot_be_trusted_is_merged_and_too_long_groups_are_dropped():
    raws = {1: "one two three", 2: "four five sex", 3: "seven eight nine"}   # the boundary word is wrong
    out, dropped = dataprep.split_clip(three_blocks(), "One two three. Four five six. Seven eight nine.",
                                       fake_transcribe(raws))
    assert [o["text"] for o in out] == ["One two three."] and dropped == 1


# -------------------------------------------------------------------- split

def seg(day, secs, n=0):
    return {"name": f"{day}-{n}.wav", "day": day, "seconds": secs}


def test_split_keeps_each_day_in_one_part_and_is_repeatable():
    segs = [seg(f"2026110{d}", 400, i) for d in range(1, 9) for i in range(2)]
    a = dataprep.split_by_day(segs)
    assert a == dataprep.split_by_day(list(reversed(segs)))
    parts = [set(a["test_days"]), set(a["validation_days"]), set(a["train_days"])]
    assert not (parts[0] & parts[1] or parts[0] & parts[2] or parts[1] & parts[2])
    assert a["test_complete"] and sum(s["seconds"] for s in segs if s["day"] in a["test_days"]) >= 900
    assert a["train"]


def test_a_frozen_test_set_never_grows_or_loses_clips():
    segs = [seg(f"2026110{d}", 400, i) for d in range(1, 9) for i in range(2)]
    first = dataprep.split_by_day(segs)
    frozen = {"days": first["test_days"], "clips": first["test"]}
    new = seg(first["test_days"][0], 400, 99)                       # new audio on a test day
    again = dataprep.split_by_day(segs + [new], frozen)
    assert again["test"] == first["test"] and new["name"] in again["held"]
    assert new["name"] not in again["train"] + again["validation"]


def test_tiny_data_gives_an_incomplete_test_set_and_never_takes_every_day():
    r = dataprep.split_by_day([seg("20261101", 300), seg("20261102", 300)])
    assert not r["test_complete"] and r["train"]


# --------------------------------------------------------------- build all

def make_clips(tmp_path, days=10, per_day=12, secs=10, label="Hello there friend."):
    clips = Clips(tmp_path / "training")
    reviews = Reviews(tmp_path / "training")
    clips.folder.mkdir(parents=True)
    import wave
    for d in range(1, days + 1):
        for k in range(per_day):
            name = f"202611{d:02d}-0900{k:02d}-000000.wav"
            with wave.open(str(clips.folder / name), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
                w.writeframes((tone(secs, .1) * 32767).astype(np.int16).tobytes())
            clips._append({"audio": name, "text": "final", "raw": "hello there friend"})
            reviews.add(name, label, "accepted")
    return clips, reviews


def test_build_writes_manifests_zip_and_a_stable_hash(tmp_path):
    clips, reviews = make_clips(tmp_path)
    kw = dict(transcribe=lambda a: "hello there friend", test_file=tmp_path / "test_days.json", terms=["Claude"])
    a = dataprep.build(clips, reviews.verdicts(), tmp_path / "prep", **kw)
    b = dataprep.build(clips, reviews.verdicts(), tmp_path / "prep2", **kw)
    assert a["hash"] == b["hash"]
    out = tmp_path / "prep" / a["hash"][:12]
    for part in ("train", "validation", "test"):
        lines = [json.loads(x) for x in (out / f"{part}.json").read_text().splitlines()]
        assert lines and set(lines[0]) == {"audio_filepath", "duration", "text"}
        assert (out / lines[0]["audio_filepath"]).exists()
        assert all(l["duration"] <= 16 for l in lines)
    names = zipfile.ZipFile(a["zip"]).namelist()
    assert "train.json" in names and "data.json" in names and any(n.startswith("audio/") for n in names)
    assert "tools/evalreport.py" in names and "terms.json" in names
    assert dataprep.data_hash(out) == a["hash"]                  # the notebook's check
    assert json.loads((tmp_path / "test_days.json").read_text())["days"]


def test_a_changed_label_changes_the_hash(tmp_path):
    clips, reviews = make_clips(tmp_path)
    kw = dict(transcribe=lambda a: "hello there friend", test_file=tmp_path / "test_days.json")
    a = dataprep.build(clips, reviews.verdicts(), tmp_path / "prep", **kw)
    reviews.add("20261101-090000-000000.wav", "Hello there my friend.", "edited")
    b = dataprep.build(clips, reviews.verdicts(), tmp_path / "prep", **kw)
    assert a["hash"] != b["hash"]


def test_rejected_and_unchecked_clips_never_reach_the_data(tmp_path):
    clips, reviews = make_clips(tmp_path, days=6, per_day=1)
    reviews.add("20261101-090000-000000.wav", "", "rejected")
    out = dataprep.build(clips, reviews.verdicts(), tmp_path / "prep",
                         transcribe=lambda a: "hello there friend", test_file=tmp_path / "t.json")
    assert "20261101-090000-000000" not in json.dumps(out["files"])
    assert out["clips_used"] == 5
