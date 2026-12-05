"""Training recordings (opt-in): each Dictation's audio kept with its final text, so a
fine-tuning dataset builds up while you use the app. Nothing leaves this PC.

The folder holds <time>.wav files and metadata.jsonl lines. A clip's first line is
{"audio", "text", "raw", "engine", "model", "session"}: the final text, what the speech
model heard before any cleanup, and where it came from. When you fix a Dictation another
line with the corrected text is added; later lines override only the fields they carry
(the last text wins). Older lines with just audio and text stay valid, and backfill()
adds the raw text to them by re-transcribing the clip on this PC."""
import json
import shutil
import wave
from datetime import datetime

import numpy as np

RATE = 16000


class Clips:
    def __init__(self, folder):
        self.folder = folder

    def save(self, audio, text, raw=None, engine="", model="", session=""):
        self.folder.mkdir(parents=True, exist_ok=True)
        name = datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".wav"
        with wave.open(str(self.folder / name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        line = {"audio": name, "text": text}
        if raw is not None:
            line.update(raw=raw, engine=engine, model=model, session=session)
        self._append(line)
        return name

    def update_text(self, name, text):
        self._append({"audio": name, "text": text})

    def _append(self, line):
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / "metadata.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    def entries(self):
        """{audio file: every field known about it, later lines overriding earlier ones}"""
        meta = self.folder / "metadata.jsonl"
        if not meta.exists():
            return {}
        out = {}
        for line in meta.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                seen = out.setdefault(e["audio"], {})
                if "text" in e and "text" in seen:
                    e = {**e, "fixed": True}      # a later text is a Fix
                seen.update(e)
        return out

    def pairs(self):
        """{audio file: final text}"""
        return {name: e["text"] for name, e in self.entries().items() if "text" in e}

    def read(self, name):
        """A clip's audio as float32 in -1..1."""
        with wave.open(str(self.folder / name), "rb") as w:
            data = w.readframes(w.getnframes())
        return np.frombuffer(data, np.int16).astype(np.float32) / 32767

    def seconds(self, name):
        with wave.open(str(self.folder / name), "rb") as w:
            return w.getnframes() / w.getframerate()

    def backfill(self, transcribe, engine, model, session, progress=None):
        """Give clips saved before raw text was kept their raw text, by running the speech
        model over the saved audio. Skips clips that have it, so it can stop and resume.
        Returns how many clips it filled."""
        todo = [n for n, e in self.entries().items() if "raw" not in e]
        done = 0
        for i, name in enumerate(todo):
            try:
                raw = transcribe(self.read(name))
            except Exception:       # a missing or unreadable clip never stops the rest
                continue
            self._append({"audio": name, "raw": raw, "raw_source": "retranscribed",
                          "engine": engine, "model": model, "session": session})
            done += 1
            if progress:
                progress(i + 1, len(todo))
        return done

    def size(self):
        if not self.folder.exists():
            return 0
        return sum(p.stat().st_size for p in self.folder.iterdir() if p.is_file())

    def delete_all(self):
        if self.folder.exists():
            shutil.rmtree(self.folder)
