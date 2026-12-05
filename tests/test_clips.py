"""Training recordings: each Dictation's audio kept with its final text."""
import numpy as np

from clips import Clips


def test_a_clip_and_its_final_text_land_together(tmp_path):
    clips = Clips(tmp_path / "training")
    name = clips.save(np.zeros(16000, np.float32), "I asked cloud.")
    clips.update_text(name, "I asked Claude.")
    assert clips.pairs() == {name: "I asked Claude."}
    assert (tmp_path / "training" / name).exists()


def test_size_is_reported_and_delete_all_empties_it(tmp_path):
    clips = Clips(tmp_path / "training")
    assert clips.size() == 0
    clips.save(np.zeros(16000, np.float32), "hello")
    assert clips.size() > 30000   # one second of 16-bit audio
    clips.delete_all()
    assert clips.size() == 0 and clips.pairs() == {}


def test_a_new_clip_keeps_the_raw_text_engine_model_and_session(tmp_path):
    clips = Clips(tmp_path / "training")
    name = clips.save(np.zeros(16000, np.float32), "I asked Claude.", raw="i asked cloud",
                      engine="Parakeet (CPU)", model="parakeet-tdt-0.6b-v2-int8", session="ab12cd34")
    clips.update_text(name, "I asked Claude, today.")   # a later Fix
    e = clips.entries()[name]
    assert e["text"] == "I asked Claude, today."        # the last text wins
    assert e["raw"] == "i asked cloud"                  # the first line keeps the rest
    assert (e["engine"], e["model"], e["session"]) == (
        "Parakeet (CPU)", "parakeet-tdt-0.6b-v2-int8", "ab12cd34")
    assert clips.pairs() == {name: "I asked Claude, today."}


def test_old_lines_without_raw_text_still_load(tmp_path):
    folder = tmp_path / "training"
    folder.mkdir()
    (folder / "metadata.jsonl").write_text('{"audio": "a.wav", "text": "hello"}\n', encoding="utf-8")
    clips = Clips(folder)
    assert clips.pairs() == {"a.wav": "hello"}
    assert "raw" not in clips.entries()["a.wav"]


def test_backfill_gives_old_clips_their_raw_text_once(tmp_path):
    clips = Clips(tmp_path / "training")
    old = clips.save(np.full(16000, 0.1, np.float32), "Final text.")             # no raw
    new = clips.save(np.zeros(16000, np.float32), "Other.", raw="other")          # has raw
    heard = []

    def transcribe(audio):
        heard.append(len(audio))
        return "final text"

    done = clips.backfill(transcribe, engine="Parakeet (CPU)", model="stock", session="s1")
    assert done == 1 and heard == [16000]
    e = clips.entries()
    assert e[old]["raw"] == "final text" and e[old]["raw_source"] == "retranscribed"
    assert e[old]["text"] == "Final text." and e[new]["raw"] == "other"
    assert clips.backfill(transcribe, engine="x", model="y", session="z") == 0   # resumable
    assert "raw_source" not in e[new]


def test_backfill_survives_a_missing_or_failing_clip(tmp_path):
    clips = Clips(tmp_path / "training")
    gone = clips.save(np.zeros(16000, np.float32), "gone")
    (tmp_path / "training" / gone).unlink()
    ok = clips.save(np.zeros(16000, np.float32), "ok")

    def transcribe(audio):
        return "ok"

    assert clips.backfill(transcribe, engine="e", model="m", session="s") == 1
    assert "raw" in clips.entries()[ok] and "raw" not in clips.entries()[gone]
