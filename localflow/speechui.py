"""What the Review page and the Speech model row say and show, as plain data.

Pure functions, no tkinter: the screens in localflow.py only draw what these return, so the
wording, thresholds and rules are tested here. Spec: docs/specs/voice-fine-tuning.md."""
from datetime import date, datetime

import modelstore
import monitor
import review
from monitor import FIRST_RUN_SECONDS

MIN_WORDS_SHOWN = 100     # a model's Fixes per 100 words show only after this many dictated words


def hours(seconds):
    return f"{seconds / 3600:.1f} h"


def progress(checked_seconds):
    """The Progress card: big number, caption, bar fill 0..1, ready flag."""
    ready = checked_seconds >= FIRST_RUN_SECONDS
    return {"big": hours(checked_seconds), "ready": ready,
            "caption": "Ready to train" if ready else "checked of 1 h needed for the first training",
            "fraction": min(1.0, checked_seconds / FIRST_RUN_SECONDS)}


def older_clips(missing, running=None):
    """The 'older clips' row, or None when every clip has raw text. running = (done, total)."""
    if running:
        return {"text": f"{running[0]:,} of {running[1]:,}", "button": None}
    if not missing:
        return None
    what = "older clip needs" if missing == 1 else "older clips need"
    return {"text": f"{missing:,} {what} a quick re-listen first", "button": "Prepare"}


def clip_tags(entry, words):
    """The muted tag on a clip card: a Fix first, then a Dictionary word."""
    if entry.get("fixed"):
        return "You fixed this"
    said = {w.strip(".,?!;:\"'").lower() for w in entry.get("text", "").split()}
    if said & {w.lower() for w in words}:
        return "Has a Dictionary word"
    return ""


def verdict(raw, typed):
    """Enter on a clip: unchanged text is 'accepted', changed text is 'edited'. Returns
    (status, label), or None when the text was emptied (nothing to train on: use Reject)."""
    label = " ".join(typed.split())
    if not label:
        return None
    return ("accepted" if label == " ".join(raw.split()) else "edited"), label


def prep_row(checked_seconds, running=False):
    """'Prepare training data': (enabled, muted line)."""
    if running:
        return False, "Cutting clips…"
    if checked_seconds < FIRST_RUN_SECONDS:
        return False, f"Needs 1 h of checked audio · you have {hours(checked_seconds)}"
    return True, ""


def retrain_line(due, why, new_seconds):
    if due:
        return f"Time to train again: {why}"
    return f"Not yet: needs 1 h of new checked audio ({hours(new_seconds)} so far)" \
        if "audio" in why else f"Not yet: {why}"


def gate_rows(report):
    """Gate rows of an imported model: [(name, detail, ok)]."""
    return [(name, g.get("detail", ""), g.get("status") == "pass")
            for name, g in report["gates"].items()]


def refused_rows(message):
    """A refused model shows its failed rows and nothing else. The message lists them after
    'failed: ' or 'failed on Colab: ' separated by '; ' or ', '; anything else is one row."""
    for marker in ("failed on Colab: ", "failed: "):
        if marker in message:
            parts = message.split(marker, 1)[1].split("; " if marker == "failed: " else ", ")
            return [(p.strip(), "", False) for p in parts if p.strip()]
    return [(message.strip(), "", False)]


def speech_model(models, setting):
    """The Speech model row: options for the segmented control, the value shown, the caption
    under the title, and whether My voice can be picked.
    models = modelstore.available() -> [(folder, label)], newest first."""
    mine = models[0] if models else None
    options = (("stock", "Stock"), ("custom", "My voice"))
    if not mine:
        return {"options": options, "value": "stock", "enabled": False,
                "caption": "No trained model yet", "folder": None}
    date = mine[0][len(modelstore.PREFIX):]
    using = setting not in ("", "stock", None) and any(f == setting for f, _ in models)
    return {"options": options, "value": "custom" if using else "stock", "enabled": True,
            "caption": f"Trained {pretty_date(date)}", "folder": setting if using else mine[0]}


def pretty_date(iso):
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day} {d:%b %Y}"


def stats_rows(rates, stock, custom):
    """Fixes per 100 words, one bar per model: [(label, value, bar fraction, kind)] or [] to
    hide the row. Hidden until some model has MIN_WORDS_SHOWN dictated words. Models that
    have not reached it are left out. kind is 'stock' or 'mine' (picks the bar colour)."""
    rows = []
    for label, version, kind in (("Stock", stock, "stock"), ("My voice", custom, "mine")):
        r = rates.get(version) if version else None
        if r and r["words"] >= MIN_WORDS_SHOWN and r["per100"] is not None:
            rows.append((label, r["per100"], kind))
    if not rows:
        return []
    top = max(v for _, v, _ in rows) or 1
    return [(label, v, v / top, kind) for label, v, kind in rows]


class ReviewState:
    """The Review queue as the page uses it: clips waiting, hours checked, clips still
    needing raw text, and the clip on screen. words() gives the Dictionary words (queue order)."""

    def __init__(self, clips, reviews, words):
        self.clips, self.reviews, self.words = clips, reviews, words
        self.queue, self.entries, self.verdicts = [], {}, {}
        self.checked, self.missing, self._sig = 0.0, 0, None

    def _signature(self):
        out = []
        for p in (self.clips.folder / "metadata.jsonl", self.reviews.path):
            try:
                st = p.stat()
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)

    def sync(self):
        """Re-read the files when they changed (a new dictation, a finished backfill). The
        order of clips already queued is kept; new ones go at the end."""
        sig = self._signature()
        if sig == self._sig:
            return False
        self._sig = sig
        self.entries, self.verdicts = self.clips.entries(), self.reviews.verdicts()
        fresh = review.queue(self.entries, self.verdicts, self.words())
        keep = [n for n in self.queue if n in set(fresh)]
        self.queue = keep + [n for n in fresh if n not in set(keep)]
        self.checked = review.verified_seconds(self.clips, self.verdicts) if self.verdicts else 0.0
        self.missing = sum(1 for e in self.entries.values() if "raw" not in e)
        return True

    @property
    def waiting(self):
        return len(self.queue)

    def current(self):
        """The clip to show: (name, entry, seconds), or None. A clip whose audio cannot be
        read is dropped from the queue."""
        while self.queue:
            name = self.queue[0]
            try:
                return name, self.entries[name], self.clips.seconds(name)
            except (OSError, EOFError):
                self.queue.pop(0)
        return None

    def skip(self):
        if self.queue:
            self.queue.append(self.queue.pop(0))

    def record(self, name, status, label=""):
        """Save a verdict for a clip and move on."""
        self.reviews.add(name, label, status)
        self.verdicts[name] = {"audio": name, "label": label, "status": status,
                               "at": datetime.now().isoformat(timespec="seconds")}
        if name in self.queue:
            self.queue.remove(name)
        if status != "rejected":
            try:
                self.checked += self.clips.seconds(name)
            except (OSError, EOFError):
                pass
        self._sig = self._signature()


def retrain_status(clips, verdicts, models_dir, rates, setting, today, stock):
    """(checked seconds since the newest trained model, due, why): what the Training data
    group and `--model-stats` both say about training again. stock = the stock model id,
    the key of its Fixes in rates."""
    mine = modelstore.available(models_dir)
    last = date.fromisoformat(mine[0][0][len(modelstore.PREFIX):]) if mine else None
    new = review.verified_seconds(clips, {n: v for n, v in verdicts.items()
                                          if last is None or v["at"][:10] > last.isoformat()})
    current = stock if setting in ("stock", "", None) else setting
    due, why = monitor.retrain_due(new, last, today, rates, current, stock)
    return new, due, why
