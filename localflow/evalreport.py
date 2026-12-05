"""Scores a new speech model against the stock one on the same clips and applies the four
ship gates (decided with the owner, docs/research/voice-fine-tuning.md, decision 7):

  1. own test-set WER at least 10% better (relative) and the bootstrap interval above zero
  2. recall of Dictionary and Starter words at least the stock model's
  3. LibriSpeech WER up by at most 0.5 points (absolute)
  4. time per clip at most 110% of stock, and int8 WER at most 0.3 points above fp32

Pure Python with no dependencies, so it runs on the PC and inside the Colab notebook.
A row is {"ref": checked text, "hyp": what the model wrote, "session": the day}."""
import random
import re


def norm(text):
    """Scoring style: lowercase, no punctuation (apostrophes stay)."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", text.lower().replace("’", "'"))).strip()


def word_errors(ref, hyp):
    """(wrong + missing + extra words, words in ref) after scoring normalisation."""
    r, h = norm(ref).split(), norm(hyp).split()
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i]
        for j, hw in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw)))
        prev = cur
    return prev[-1], len(r)


def wer(rows):
    """Word error rate in percent over all rows."""
    errors = words = 0
    for r in rows:
        e, n = word_errors(r["ref"], r["hyp"])
        errors, words = errors + e, words + n
    return 100 * errors / words if words else 0.0


def term_recall(rows, terms):
    """Of the times a term was said (in the checked text), how often the model wrote it."""
    said = hit = 0
    for t in terms:
        t = norm(t)
        for r in rows:
            ref, hyp = f" {norm(r['ref'])} ", f" {norm(r['hyp'])} "
            n = ref.count(f" {t} ")
            said += n
            hit += min(n, hyp.count(f" {t} "))
    return hit / said if said else 1.0


def bootstrap_gain(stock, new, rounds=1000, seed=0):
    """95% interval for how much of the stock error the new model removed, (stock-new)/stock.
    Whole sessions are resampled, not single clips: clips from one day are alike."""
    days = {}
    for a, b in zip(stock, new):
        days.setdefault(a["session"], []).append((word_errors(a["ref"], a["hyp"]), word_errors(b["ref"], b["hyp"])))
    keys, rng, gains = sorted(days), random.Random(seed), []
    for _ in range(rounds):
        es = en = words = 0
        for k in (rng.choice(keys) for _ in keys):
            for (s, n), (m, _) in days[k]:
                es, en, words = es + s, en + m, words + n
        if es:
            gains.append((es - en) / es)
    gains.sort()
    return (gains[int(.025 * len(gains))], gains[int(.975 * len(gains)) - 1]) if gains else (0.0, 0.0)


def _gate(ok, detail):
    return {"status": "pass" if ok else "fail", "detail": detail}


def evaluate(own_stock, own_new, libri_stock, libri_new, terms, speed, fp32_wer):
    """The report. speed is {"stock_s", "new_s"} seconds per clip on the Ryzen, or None
    until the import command has measured it; fp32_wer is the new model's own-test WER
    before int8 (so the int8 cost can be checked)."""
    ws, wn = wer(own_stock), wer(own_new)
    gain = (ws - wn) / ws if ws else 0.0
    lo, hi = bootstrap_gain(own_stock, own_new)
    rs, rn = term_recall(own_stock, terms), term_recall(own_new, terms)
    ls, ln = wer(libri_stock), wer(libri_new)
    gates = {
        "own_wer": _gate(gain >= .10 and lo > 0,
                         f"{ws:.2f}% -> {wn:.2f}% ({gain:+.0%} fewer errors, interval {lo:+.0%} to {hi:+.0%})"),
        "terms": _gate(rn >= rs, f"Dictionary and Starter words found: {rs:.0%} -> {rn:.0%}"),
        "librispeech": _gate(ln - ls <= .5, f"LibriSpeech {ls:.2f}% -> {ln:.2f}% ({ln - ls:+.2f} points)"),
        "speed_int8": {"status": "pending", "detail": "speed is measured when the model is imported"},
    }
    report = {"own_wer": {"stock": ws, "new": wn, "gain": gain, "ci": [lo, hi]},
              "term_recall": {"stock": rs, "new": rn}, "librispeech": {"stock": ls, "new": ln},
              "int8_wer": wn, "fp32_wer": fp32_wer, "gates": gates}
    return add_speed(report, speed) if speed else _finish(report)


def add_speed(report, speed):
    """Fill in gate 4 once the time per clip is known (the import command does this)."""
    ratio = speed["new_s"] / speed["stock_s"]
    cost = report["int8_wer"] - report["fp32_wer"]
    report["speed"] = dict(speed, ratio=ratio)
    report["gates"]["speed_int8"] = _gate(
        ratio <= 1.10 and cost <= .3, f"{ratio:.0%} of stock time, int8 {cost:+.2f} points over fp32")
    return _finish(report)


def _finish(report):
    report["passed"] = all(g["status"] == "pass" for g in report["gates"].values())
    return report
