"""Custom ("My voice") speech models on this PC: import a trained one, check it, measure
its speed, refuse it if any ship gate fails, and choose which one the app runs.

A model is a folder models/myvoice-YYYY-MM-DD/ holding the four onnx-asr int8 files,
config.json, report.json (the Colab scores and gates) and files.json (a checksum per
file, written by the notebook). The app never trusts a folder that fails problems()."""
import hashlib
import json
import shutil
import statistics
import time
from pathlib import Path

PREFIX = "myvoice-"
FILES = ("encoder-model.int8.onnx", "decoder_joint-model.int8.onnx", "vocab.txt", "config.json")
KEEP = 2     # custom models kept besides Stock


class Refused(Exception):
    """The model must not be used; the message says which gate or check failed."""


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def problems(folder):
    """What is wrong with a model folder (empty list = usable)."""
    folder, found = Path(folder), []
    try:
        sums = json.loads((folder / "files.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["files.json is missing or unreadable"]
    for name in FILES:
        path = folder / name
        if not path.exists():
            found.append(f"{name} is missing")
        elif sums.get(name) != _sha(path):
            found.append(f"{name} does not match its hash (changed or damaged)")
    try:
        json.loads((folder / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        found.append("report.json is missing or unreadable")
    return found


def _report(folder):
    return json.loads((Path(folder) / "report.json").read_text(encoding="utf-8"))


def measure_speed(stock, new, audios, clock=time.perf_counter, warmup=1):
    """Median seconds to transcribe one clip, for the stock model and the new one."""
    def median(model):
        for a in audios[:warmup]:
            model.recognize(a, sample_rate=16000)
        times = []
        for a in audios:
            t = clock()
            model.recognize(a, sample_rate=16000)
            times.append(clock() - t)
        return statistics.median(times)
    return {"stock_s": median(stock), "new_s": median(new)}


def import_model(src, models, measure, active=None):
    """Copy a trained model from src (Drive folder) into models/, test its speed with
    measure(folder) -> {"stock_s", "new_s"}, and keep it only if every gate passes.
    Returns the final report. Raises Refused and leaves nothing behind otherwise."""
    import evalreport
    src, models = Path(src), Path(models)
    bad = problems(src)
    if bad:
        raise Refused("not imported: " + "; ".join(bad))
    report = _report(src)
    failed = [k for k, g in report["gates"].items() if g["status"] == "fail"]
    if failed:
        raise Refused("not imported, failed on Colab: " + ", ".join(failed))
    dest = models / src.name
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    try:
        for name in FILES + ("files.json", "report.json", "card.md"):
            if (src / name).exists():
                shutil.copy2(src / name, dest / name)
        bad = problems(dest)
        if bad:
            raise Refused("copy is damaged: " + "; ".join(bad))
        report = evalreport.add_speed(report, measure(dest))
        failed = [f"{k} ({g['detail']})" for k, g in report["gates"].items() if g["status"] != "pass"]
        if failed:
            raise Refused("not imported, failed: " + "; ".join(failed))
        (dest / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    keep = {n for n, _ in available(models)[:KEEP]} | {active, dest.name}
    for p in models.iterdir():
        if p.is_dir() and p.name.startswith(PREFIX) and p.name not in keep:
            shutil.rmtree(p, ignore_errors=True)
    return report


def available(models):
    """[(folder name, label)] of usable models that passed every gate, newest first."""
    models, out = Path(models), []
    if models.exists():
        for p in sorted(models.iterdir(), reverse=True):
            if p.is_dir() and p.name.startswith(PREFIX) and not problems(p) and _report(p).get("passed"):
                out.append((p.name, f"My voice ({p.name[len(PREFIX):]})"))
    return out


def load(setting, models, loader):
    """(model, folder name or None, notice or None). loader(folder or None) loads a model,
    None meaning Stock. A custom model that cannot be loaded falls back to Stock."""
    path, notice = choose(setting, models)
    if path is not None:
        try:
            return loader(path), path.name, None
        except Exception as e:
            notice = f"{path.name} failed to load ({e}), using the stock model"
    return loader(None), None, notice


def choose(setting, models):
    """(folder or None, notice or None) for the speech_model setting. None means run Stock;
    a notice is set when the choice could not be honoured."""
    if setting in ("", "stock", None):
        return None, None
    path = Path(models) / setting
    if not path.is_dir():
        return None, f"{setting} was not found, using the stock model"
    bad = problems(path)
    if bad:
        return None, f"{setting} cannot be used ({bad[0]}), using the stock model"
    return path, None
