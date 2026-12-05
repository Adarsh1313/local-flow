"""Scoring a new speech model against the stock one, and the four ship gates."""
import evalreport as ev


def rows(pairs):
    return [{"ref": r, "hyp": h, "session": s} for r, h, s in pairs]


def test_scoring_ignores_case_and_punctuation():
    assert ev.norm("Hello, World! It's 5.") == "hello world it's 5"
    assert ev.word_errors("Hello, world.", "hello world") == (0, 2)


def test_word_errors_count_substitutions_deletions_and_insertions():
    assert ev.word_errors("a b c d", "a x c") == (2, 4)       # one wrong, one missing
    assert ev.word_errors("a b", "a b c") == (1, 2)           # one extra
    assert ev.word_errors("", "x") == (1, 0)


def test_wer_is_a_percentage_over_all_clips():
    r = rows([("a b c d", "a b c d", "s1"), ("e f", "e x", "s2")])
    assert ev.wer(r) == 100 * 1 / 6


def test_term_recall_counts_only_terms_that_were_said():
    r = rows([("ask Claude about Parakeet", "ask cloud about parakeet", "s")])
    assert ev.term_recall(r, ["Claude", "Parakeet", "Ollama"]) == 0.5   # Ollama was never said


def test_bootstrap_says_a_real_gain_is_real_and_noise_is_not():
    stock = rows([("a b c d e f g h", "a x c d e f g h", f"s{i}") for i in range(8)])
    better = rows([("a b c d e f g h", "a b c d e f g h", f"s{i}") for i in range(8)])
    lo, hi = ev.bootstrap_gain(stock, better)
    assert lo > 0 and hi <= 1
    same = ev.bootstrap_gain(stock, stock)
    assert same[0] <= 0 <= same[1]


def good(**over):
    base = dict(own_stock=rows([("a b c d e f g h i j", "a x c d e f g h i j", f"s{i}") for i in range(10)]),
                own_new=rows([("a b c d e f g h i j", "a b c d e f g h i j", f"s{i}") for i in range(10)]),
                libri_stock=rows([("x y z", "x y z", "l")] * 20), libri_new=rows([("x y z", "x y z", "l")] * 20),
                terms=["a"], speed={"stock_s": 1.0, "new_s": 1.05}, fp32_wer=0.0)
    base.update(over)
    return base


def test_a_good_model_passes_every_gate():
    r = ev.evaluate(**good())
    assert r["passed"] and all(g["status"] == "pass" for g in r["gates"].values())


def test_each_gate_can_fail_alone():
    own_bad = rows([("a b c d e f g h i j", "a x c d e f g h i j", f"s{i}") for i in range(10)])
    assert ev.evaluate(**good(own_new=own_bad))["gates"]["own_wer"]["status"] == "fail"
    lost_term = rows([("a b c d e f g h i j", "q b c d e f g h i j", f"s{i}") for i in range(10)])
    assert ev.evaluate(**good(own_new=lost_term, own_stock=lost_term))["gates"]["terms"]["status"] == "pass"
    worse = good(libri_new=rows([("x y z " * 10, "x y q " * 10, "l")] * 5),
                 libri_stock=rows([("x y z " * 10, "x y z " * 10, "l")] * 5))
    assert ev.evaluate(**worse)["gates"]["librispeech"]["status"] == "fail"
    slow = ev.evaluate(**good(speed={"stock_s": 1.0, "new_s": 1.2}))
    assert slow["gates"]["speed_int8"]["status"] == "fail" and not slow["passed"]
    lossy = ev.evaluate(**good(fp32_wer=-1.0))                # int8 more than 0.3 points above fp32
    assert lossy["gates"]["speed_int8"]["status"] == "fail"


def test_speed_is_pending_until_it_is_measured_on_the_ryzen():
    r = ev.evaluate(**good(speed=None))
    assert r["gates"]["speed_int8"]["status"] == "pending" and not r["passed"]
    r2 = ev.add_speed(r, {"stock_s": 1.0, "new_s": 1.0})
    assert r2["passed"]
