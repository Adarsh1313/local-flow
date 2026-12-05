"""Turns checked training clips into NeMo training data. Pure and local: it reads the
clips and the Review verdicts, and writes manifests, segment audio, a data hash and a zip
the owner copies to their own Drive. Nothing here uploads.

  label   -> normalise_label: one fixed set of rules, the same every run
  clip    -> split_clip: cut into pieces of at most 16 s, label split where words line up
  pieces  -> split_by_day: train / validation / frozen test, one day never in two parts
  all     -> build: audio/, train.json, validation.json, test.json, data.json, a zip"""
import hashlib
import json
import re
import shutil
import wave
import zipfile
from datetime import datetime
from difflib import SequenceMatcher

import numpy as np

RATE = 16000
MAX_SEG = 16.0        # NeMo drops anything longer than about this
MIN_SEG = 1.0
TEST_SECONDS = 900    # frozen test set: 15 min
VAL_SECONDS = 300     # validation: 5 min

FILLER = re.compile(r"\b(?:um+|uh+|erm|er|hmm+|mm+)\b[,.]?\s*", re.I)
REPEAT = re.compile(r"\b([A-Za-z']+)(?:[ ,]+\1\b)+", re.I)
QUOTES = {"‘": "'", "’": "'", "“": '"', "”": '"'}


def normalise_label(text):
    """Parakeet's own style, nothing it would never write: no list markers or line breaks,
    no $, no fillers or immediate repeats, only characters its tokenizer knows."""
    text = re.sub(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+", "", text)
    for a, b in QUOTES.items():
        text = text.replace(a, b)
    text = FILLER.sub("", text.replace("\n", " "))
    text = REPEAT.sub(r"\1", text)
    text = "".join(c for c in text if c.isascii() and (c.isalnum() or c in " .,?!'-:;\""))
    text = re.sub(r"\s+([.,?!;:])", r"\1", text)
    text = re.sub(r"([,;:?!])(?=[A-Za-z])", r"\1 ", text)
    return re.sub(r"\s+", " ", text).strip(" -")


def _key(word):
    return re.sub(r"[^a-z0-9']", "", word.lower())


# ----------------------------------------------------------------- segments

def cut_points(audio, max_s=MAX_SEG):
    """[(start, end)] sample ranges of at most max_s, cut where it is quietest."""
    hop, n, limit = RATE // 50, len(audio), int(max_s * RATE)
    frames = n // hop
    energy = np.sqrt((audio[:frames * hop].reshape(frames, hop) ** 2).mean(1)) if frames else np.zeros(0)
    cuts, pos = [], 0
    while n - pos > limit:
        lo, hi = (pos + limit // 2) // hop, min((pos + limit) // hop, frames)
        window = energy[lo:hi]
        quiet = np.flatnonzero(window <= window.min() + 1e-6)
        cut = (lo + int(quiet[len(quiet) // 2])) * hop + hop // 2
        cut = min(max(cut, pos + hop), pos + limit)
        cuts.append((pos, cut))
        pos = cut
    cuts.append((pos, n))
    return cuts


def split_clip(audio, label, transcribe, max_s=MAX_SEG):
    """([{start, end, text}], dropped). A clip up to max_s stays whole. A longer one is cut
    at pauses, each piece is transcribed, and the checked label is split only at a cut where
    the words on both sides match the label; anything unsure is merged, and a piece that is
    then too long, or that matches the label too little, is dropped, never guessed."""
    n = len(audio)
    if n < MIN_SEG * RATE:
        return [], 1
    if n <= max_s * RATE:
        return [{"start": 0, "end": n, "text": label}], 0
    pieces = []
    for s, e in cut_points(audio, max_s):
        words = [w for w in (_key(x) for x in transcribe(audio[s:e]).split()) if w]
        if words:
            pieces.append((s, e, words))
    tokens = []
    for tok in label.split():
        if _key(tok) or not tokens:
            tokens.append(tok)
        else:
            tokens[-1] += " " + tok          # a lone dash or mark rides with its word
    heard = [w for _, _, ws in pieces for w in ws]
    match = {}
    for a, b, size in SequenceMatcher(None, heard, [_key(t) for t in tokens], autojunk=False).get_matching_blocks():
        match.update({a + i: b + i for i in range(size)})
    groups, first, bound, label_at = [], 0, 0, 0
    for i, (s, e, ws) in enumerate(pieces):
        bound += len(ws)
        last = i == len(pieces) - 1
        clean = bound < len(heard) and (bound - 1) in match and bound in match \
            and match[bound] == match[bound - 1] + 1
        if last or clean:
            cut = len(tokens) if last else match[bound]
            groups.append((pieces[first][0], e, heard[bound - sum(len(p[2]) for p in pieces[first:i + 1]):bound],
                           bound - sum(len(p[2]) for p in pieces[first:i + 1]), tokens[label_at:cut]))
            first, label_at = i + 1, cut
    out, dropped = [], 0
    for s, e, ws, start, toks in groups:
        matched = sum(1 for k in range(start, start + len(ws)) if k in match)
        if (e - s) / RATE > max_s + 1 or (e - s) / RATE < MIN_SEG or not toks or matched < len(ws) / 2:
            dropped += 1
        else:
            out.append({"start": s, "end": e, "text": " ".join(toks)})
    return out, dropped


# -------------------------------------------------------------------- split

def _order(day):
    return hashlib.sha1(("localflow" + day).encode()).hexdigest()


def split_by_day(segs, frozen=None, test_s=TEST_SECONDS, val_s=VAL_SECONDS):
    """Whole days go to one part only, so two takes of one sentence never straddle train
    and test. Days are picked in a fixed pseudo-random order. With a frozen test set
    ({"days", "clips"}) the test pieces are exactly those clips; later clips from a test
    day are held back (in neither train nor test)."""
    secs = {}
    for s in segs:
        secs[s["day"]] = secs.get(s["day"], 0) + s["seconds"]
    order = sorted(secs, key=_order)
    if frozen:
        test_days, complete = list(frozen["days"]), True
    else:
        test_days, got = [], 0
        for d in order:
            if got >= test_s or len(test_days) >= len(order) - 1:
                break
            test_days.append(d)
            got += secs[d]
        complete = got >= test_s
    rest = [d for d in order if d not in test_days]
    val_days, got = [], 0
    for d in rest:
        if got >= val_s or len(val_days) >= len(rest) - 1:
            break
        val_days.append(d)
        got += secs[d]
    out = {"test_days": test_days, "validation_days": val_days, "test_complete": complete,
           "train_days": [d for d in rest if d not in val_days],
           "test": [], "validation": [], "train": [], "held": []}
    frozen_clips = set(frozen["clips"]) if frozen else None
    for s in sorted(segs, key=lambda s: s["name"]):
        if s["day"] in test_days:
            if frozen_clips is None or s.get("clip", s["name"]) in frozen_clips:
                out["test"].append(s["name"])
            else:
                out["held"].append(s["name"])
        else:
            out["validation" if s["day"] in val_days else "train"].append(s["name"])
    return out


# -------------------------------------------------------------------- build

def _write_wav(path, audio):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


def data_hash(folder):
    """The hash build() recorded, recomputed from the files in folder (a built or unzipped
    data folder). The notebook checks it so a run always trains on the data it names."""
    from pathlib import Path
    folder, digest = Path(folder), hashlib.sha256()
    for part in ("train", "validation", "test"):
        for line in (folder / f"{part}.json").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            name = Path(row["audio_filepath"]).stem
            sha = hashlib.sha256((folder / row["audio_filepath"]).read_bytes()).hexdigest()
            digest.update(f"{part}|{name}|{sha}|{row['duration']}|{row['text']}\n".encode())
    return digest.hexdigest()


def build(clips, verdicts, out_root, transcribe, test_file, terms=()):
    """Write the training data for every checked clip into out_root/<hash>/ and return a
    summary. terms are your Dictionary and Starter words, kept in terms.json so the report
    can check them. The first time the test set is big enough it is frozen in test_file."""
    from pathlib import Path
    out_root, test_file = Path(out_root), Path(test_file)
    frozen = json.loads(test_file.read_text(encoding="utf-8")) if test_file.exists() else None
    work = out_root / "_building"
    shutil.rmtree(work, ignore_errors=True)
    (work / "audio").mkdir(parents=True)
    entries, segs, dropped, used = clips.entries(), [], 0, 0
    skipped = {"rejected": 0, "no_label": 0, "unreadable": 0}
    for name, v in sorted(verdicts.items()):
        if v["status"] == "rejected":
            skipped["rejected"] += 1
            continue
        label = normalise_label(v["label"])
        if not label or name not in entries:
            skipped["no_label"] += 1
            continue
        try:
            audio = clips.read(name)
        except (OSError, wave.Error):
            skipped["unreadable"] += 1
            continue
        pieces, lost = split_clip(audio, label, transcribe)
        dropped += lost
        used += bool(pieces)
        for k, p in enumerate(pieces):
            stem = f"{name[:-4]}_{k}"
            _write_wav(work / "audio" / (stem + ".wav"), audio[p["start"]:p["end"]])
            segs.append({"name": stem, "clip": name, "day": name[:8], "text": p["text"],
                         "seconds": round((p["end"] - p["start"]) / RATE, 3)})
    split = split_by_day(segs, frozen)
    by_name, lines, digest = {s["name"]: s for s in segs}, [], hashlib.sha256()
    for part in ("train", "validation", "test"):
        rows = []
        for n in split[part]:
            s = by_name[n]
            rows.append({"audio_filepath": f"audio/{n}.wav", "duration": s["seconds"], "text": s["text"]})
            sha = hashlib.sha256((work / "audio" / f"{n}.wav").read_bytes()).hexdigest()
            digest.update(f"{part}|{n}|{sha}|{s['seconds']}|{s['text']}\n".encode())
        (work / f"{part}.json").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        lines.append((part, rows))
    (work / "terms.json").write_text(json.dumps(sorted(set(terms))), encoding="utf-8")
    h = digest.hexdigest()
    if frozen is None and split["test_complete"]:
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text(json.dumps({"days": split["test_days"], "clips": sorted(
            {by_name[n]["clip"] for n in split["test"]})}), encoding="utf-8")
    info = {"hash": h, "built": datetime.now().isoformat(timespec="seconds"),
            "clips_used": used, "dropped_pieces": dropped, "skipped_clips": skipped,
            "held_pieces": len(split["held"]), "test_complete": split["test_complete"],
            "parts": {p: {"pieces": len(r), "minutes": round(sum(x["duration"] for x in r) / 60, 1)}
                      for p, r in lines},
            "days": {k: split[k + "_days"] for k in ("train", "validation", "test")}}
    (work / "data.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    final = out_root / h[:12]
    shutil.rmtree(final, ignore_errors=True)
    work.rename(final)
    zip_path = final / f"localflow-data-{h[:12]}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(final.rglob("*")):
            if f.is_file() and f != zip_path:
                z.write(f, f.relative_to(final).as_posix())
        for tool in ("dataprep.py", "evalreport.py"):      # the notebook imports these from the zip
            z.write(Path(__file__).with_name(tool), "tools/" + tool)
    return {**info, "dir": final, "zip": zip_path, "files": [s["name"] + ".wav" for s in segs]}
