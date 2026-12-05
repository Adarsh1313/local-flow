"""Importing a trained model: check it, measure its speed, refuse failed gates, keep two."""
import hashlib
import json

import pytest

import evalreport
import modelstore as ms


def passing_report(**over):
    ok = {"status": "pass", "detail": ""}
    r = {"gates": {"own_wer": ok, "terms": ok, "librispeech": ok,
                   "speed_int8": {"status": "pending", "detail": ""}},
         "int8_wer": 5.0, "fp32_wer": 5.0, "passed": False, "data_hash": "abc"}
    r.update(over)
    return r


def make_model(root, name="myvoice-2026-12-20", report=None, skip=None, tamper=False):
    d = root / name
    d.mkdir(parents=True)
    files = {f: f"data of {f}" for f in ms.FILES}
    for f, text in files.items():
        (d / f).write_text(text)
    (d / "report.json").write_text(json.dumps(report or passing_report()))
    sums = {f: hashlib.sha256(t.encode()).hexdigest() for f, t in files.items()}
    (d / "files.json").write_text(json.dumps(sums))
    if tamper:
        (d / ms.FILES[0]).write_text("changed")
    if skip:
        (d / skip).unlink()
    return d


FAST = {"stock_s": 1.0, "new_s": 1.0}


def test_a_complete_model_has_no_problems(tmp_path):
    assert ms.problems(make_model(tmp_path)) == []


def test_missing_and_changed_files_are_found(tmp_path):
    assert any("vocab.txt" in p for p in ms.problems(make_model(tmp_path, skip="vocab.txt")))
    assert any("changed" in p or "hash" in p for p in ms.problems(make_model(tmp_path / "b", tamper=True)))


def test_import_copies_only_what_the_app_needs_and_keeps_the_passed_report(tmp_path):
    src = make_model(tmp_path / "drive")
    models = tmp_path / "models"
    out = ms.import_model(src, models, lambda folder: FAST)
    assert out["passed"] and (models / "myvoice-2026-12-20" / "encoder-model.int8.onnx").exists()
    assert not (models / "myvoice-2026-12-20" / "encoder-model.onnx").exists()
    saved = json.loads((models / "myvoice-2026-12-20" / "report.json").read_text())
    assert saved["gates"]["speed_int8"]["status"] == "pass" and saved["passed"]


def test_a_failed_gate_refuses_the_import_and_leaves_nothing_behind(tmp_path):
    src = make_model(tmp_path / "drive")
    models = tmp_path / "models"
    with pytest.raises(ms.Refused) as e:
        ms.import_model(src, models, lambda folder: {"stock_s": 1.0, "new_s": 1.5})
    assert "speed_int8" in str(e.value)
    assert not (models / "myvoice-2026-12-20").exists()


def test_a_model_that_failed_on_colab_is_refused_before_the_speed_test(tmp_path):
    bad = passing_report()
    bad["gates"]["own_wer"] = {"status": "fail", "detail": "6% -> 6%"}
    src = make_model(tmp_path / "drive", report=bad)
    with pytest.raises(ms.Refused):
        ms.import_model(src, tmp_path / "models", lambda f: pytest.fail("should not measure speed"))


def test_a_broken_copy_is_refused(tmp_path):
    src = make_model(tmp_path / "drive", tamper=True)
    with pytest.raises(ms.Refused):
        ms.import_model(src, tmp_path / "models", lambda f: FAST)


def test_only_the_latest_two_custom_models_are_kept_and_the_active_one_is_safe(tmp_path):
    models = tmp_path / "models"
    for day in ("10", "11", "12"):
        src = make_model(tmp_path / f"d{day}", name=f"myvoice-2026-12-{day}")
        ms.import_model(src, models, lambda f: FAST, active="myvoice-2026-12-10")
    names = sorted(p.name for p in models.iterdir())
    assert "myvoice-2026-12-12" in names and "myvoice-2026-12-11" in names
    assert "myvoice-2026-12-10" in names                       # protected: it is in use


def test_oldest_goes_when_nothing_protects_it(tmp_path):
    models = tmp_path / "models"
    for day in ("10", "11", "12"):
        ms.import_model(make_model(tmp_path / f"d{day}", name=f"myvoice-2026-12-{day}"), models, lambda f: FAST)
    assert sorted(p.name for p in models.iterdir()) == ["myvoice-2026-12-11", "myvoice-2026-12-12"]


def test_the_picker_lists_passed_models_newest_first(tmp_path):
    models = tmp_path / "models"
    for day in ("10", "12"):
        ms.import_model(make_model(tmp_path / f"d{day}", name=f"myvoice-2026-12-{day}"), models, lambda f: FAST)
    assert ms.available(models) == [("myvoice-2026-12-12", "My voice (2026-12-12)"),
                                    ("myvoice-2026-12-10", "My voice (2026-12-10)")]
    assert ms.available(tmp_path / "none") == []


def test_choose_falls_back_to_stock_for_anything_unusable(tmp_path):
    models = tmp_path / "models"
    ms.import_model(make_model(tmp_path / "d", name="myvoice-2026-12-12"), models, lambda f: FAST)
    assert ms.choose("myvoice-2026-12-12", models) == (models / "myvoice-2026-12-12", None)
    assert ms.choose("stock", models) == (None, None)
    path, note = ms.choose("myvoice-2026-01-01", models)
    assert path is None and "not found" in note
    (models / "myvoice-2026-12-12" / "vocab.txt").unlink()
    path, note = ms.choose("myvoice-2026-12-12", models)
    assert path is None and note


def test_speed_is_the_median_time_per_clip(tmp_path):
    t = [0.0]

    class Model:
        def __init__(self, cost):
            self.cost = cost

        def recognize(self, audio, sample_rate=16000):
            t[0] += self.cost
            return ""

    got = ms.measure_speed(Model(1.0), Model(1.1), [object()] * 5, clock=lambda: t[0], warmup=1)
    assert round(got["stock_s"], 3) == 1.0 and round(got["new_s"], 3) == 1.1


def test_load_uses_the_chosen_model_or_falls_back_to_stock_with_a_notice(tmp_path):
    models = tmp_path / "models"
    ms.import_model(make_model(tmp_path / "d", name="myvoice-2026-12-12"), models, lambda f: FAST)
    seen = []

    def loader(folder):
        seen.append(folder)
        if folder is not None and broken[0]:
            raise RuntimeError("bad onnx")
        return "custom" if folder else "stock"

    broken = [False]
    assert ms.load("myvoice-2026-12-12", models, loader) == ("custom", "myvoice-2026-12-12", None)
    broken[0] = True
    model, name, notice = ms.load("myvoice-2026-12-12", models, loader)
    assert (model, name) == ("stock", None) and "bad onnx" in notice
    assert ms.load("stock", models, loader) == ("stock", None, None)
