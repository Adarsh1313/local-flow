"""Review queue logic: which training clips to check next, what was decided, and how much
checked audio there is. Pure and local; the screen that shows it is separate.

A clip is verified when its label was accepted as it is or edited. A rejected clip
(silence, music, another speaker) is never trained on. Verdicts are appended to
review.jsonl next to the clips; the last one for a clip wins."""
import json
from datetime import datetime

DONE = ("accepted", "edited", "rejected")
FIRST_RUN_SECONDS = 3600     # the first training run waits for 1 h of verified audio


class Reviews:
    def __init__(self, folder):
        self.path = folder / "review.jsonl"

    def add(self, audio, label, status):
        assert status in DONE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = {"audio": audio, "label": label, "status": status,
                "at": datetime.now().isoformat(timespec="seconds")}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    def verdicts(self):
        """{audio file: its latest verdict}"""
        if not self.path.exists():
            return {}
        out = {}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                e = json.loads(line)
                out[e["audio"]] = e
        return out


def queue(entries, verdicts, words):
    """Clips still to check, most useful first: clips you Fixed, then clips whose final
    text has one of your Dictionary words, then the rest, oldest first inside each group.
    Clips without raw text wait for the backfill, since there is nothing to show yet."""
    words = {w.lower() for w in words}

    def rank(item):
        name, e = item
        if e.get("fixed"):
            return 0, name
        said = {w.strip(".,?!;:\"'").lower() for w in e["text"].split()}
        return (1 if said & words else 2), name

    todo = [(n, e) for n, e in entries.items()
            if n not in verdicts and "raw" in e and "text" in e]
    return [n for n, _ in sorted(todo, key=rank)]


def verified_seconds(clips, verdicts):
    return sum(clips.seconds(n) for n, v in verdicts.items() if v["status"] != "rejected")
