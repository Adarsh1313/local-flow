"""Fixes per 100 dictated words for each speech model: how real use compares the models.

Each dictation adds its word count, each Fix adds its count, both tagged with the model
version that heard it. Local file, no telemetry. Lower is better."""
import json
from datetime import timedelta

FIRST_RUN_SECONDS = 3600     # checked audio needed to train (first run and each later one)
MIN_DAYS = 30                # at most one training a month
MIN_WORDS = 500              # fewer words than this is too noisy to call a model worse


class Monitor:
    def __init__(self, path):
        self.path = path

    def _add(self, model, **n):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"model": model, **n}) + "\n")

    def dictation(self, model, words):
        self._add(model, words=words)

    def fixes(self, model, count):
        self._add(model, fixes=count)

    def rates(self):
        """{model: {"words", "fixes", "per100"}}; per100 is None until it has words."""
        out = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    e = json.loads(line)
                    r = out.setdefault(e["model"], {"words": 0, "fixes": 0})
                    r["words"] += e.get("words", 0)
                    r["fixes"] += e.get("fixes", 0)
        for r in out.values():
            r["per100"] = round(100 * r["fixes"] / r["words"], 2) if r["words"] else None
        return out


def retrain_due(new_seconds, last_trained, today, rates, current, stock="stock"):
    """(due, why). Train when there is at least 1 h of newly checked audio, or the current
    custom model makes more Fixes per 100 words than Stock, and at least a month has gone
    by since the last training. The first training only waits for the hour."""
    if last_trained and today < last_trained + timedelta(days=MIN_DAYS):
        return False, "less than a month since the last training"
    if new_seconds >= FIRST_RUN_SECONDS:
        return True, f"{new_seconds / 3600:.1f} h of newly checked audio"
    mine, base = rates.get(current), rates.get(stock)
    if current != stock and mine and base and mine["words"] >= MIN_WORDS and base["words"] >= MIN_WORDS \
            and mine["per100"] > base["per100"]:
        return True, f"Fixes per 100 words is worse ({mine['per100']} vs stock {base['per100']})"
    return False, "not enough new checked audio"
