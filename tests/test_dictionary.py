"""The Dictionary: learning from Fixes, then swapping words in later Dictations."""
import json

from dictionary import Dictionary, Learned, Refused, Waiting, describe


def fresh(tmp_path):
    return Dictionary(tmp_path / "dictionary.json")


def test_a_one_off_fix_is_not_learned(tmp_path):
    d = fresh(tmp_path)
    assert isinstance(d.learn("cloud", "Claude", ["code"]), Waiting)
    assert d.apply("I asked cloud about it.") == "I asked cloud about it."


def test_the_same_fix_twice_is_learned(tmp_path):
    d = fresh(tmp_path)
    d.learn("Lukendra", "Lokendra", [])
    assert isinstance(d.learn("Lukendra", "Lokendra", []), Learned)
    assert d.apply("Call Lukendra today.") == "Call Lokendra today."


def test_a_fix_made_in_history_is_learned_at_once(tmp_path):
    d = fresh(tmp_path)
    assert isinstance(d.learn("cloud", "Claude", ["code"], "manual"), Learned)
    assert d.apply("I asked cloud about it.") == "I asked Claude about it."


def test_a_different_second_fix_starts_over(tmp_path):
    d = fresh(tmp_path)
    d.learn("patch", "batch", [])
    assert isinstance(d.learn("patch", "match", []), Waiting)
    assert d.apply("the next patch") == "the next patch"


def test_very_common_word_needs_three_fixes_and_only_swaps_next_to_its_words(tmp_path):
    d = fresh(tmp_path)
    assert d.learn("New", "Nuvo", ["health"]) == Waiting("New", "Nuvo", 2)
    assert isinstance(d.learn("New", "Nuvo", ["health"]), Waiting)
    assert isinstance(d.learn("New", "Nuvo", ["health"]), Learned)
    assert d.apply("Nuvo health, a new idea") == "Nuvo health, a new idea"
    assert d.apply("New health is here") == "Nuvo health is here"


def test_tiny_words_are_never_learned(tmp_path):
    d = fresh(tmp_path)
    for _ in range(3):
        outcome = d.learn("to", "tWo", ["design"])
    assert isinstance(outcome, Refused) and outcome.reason
    assert d.apply("need to go") == "need to go"


def test_numbers_are_never_learned(tmp_path):
    d = fresh(tmp_path)
    for heard, wanted in (("2 50", "250"), ("seven", "7am"), ("one", "1"), ("1", "One"), ("second", "2nd")):
        assert isinstance(d.learn(heard, wanted, [], "manual"), Refused)
    assert isinstance(d.learn("other thirteen thirteen", "Adarsh1313", [], "manual"), Learned)


def test_a_fix_you_turned_off_is_refused_with_a_reason(tmp_path):
    d = fresh(tmp_path)
    d.learn("Bodhi", "Boardy", [], "manual")
    d.set_mode("Bodhi", "off")
    outcome = d.learn("Bodhi", "Boardy", [])
    assert isinstance(outcome, Refused) and outcome.reason
    assert d.apply("Bodhi said hi") == "Bodhi said hi"


def test_learning_survives_a_restart(tmp_path):
    fresh(tmp_path).learn("cloud", "Claude", [], "manual")
    assert fresh(tmp_path).apply("cloud code") == "Claude code"


def test_old_switched_off_fixes_are_rechecked(tmp_path):
    path = tmp_path / "dictionary.json"
    path.write_text(json.dumps([
        {"heard": "codecs", "wanted": "Claude", "source": "learned", "mode": "off", "context": [], "count": 1},
        {"heard": "man", "wanted": "manan", "source": "learned", "mode": "off", "context": [], "count": 1},
    ]), encoding="utf-8")
    d = Dictionary(path)
    assert d.apply("the man") == "the man"
    assert "man" in [e["heard"] for e in d.not_applied()]


def test_old_auto_learned_mistakes_are_cleaned_up(tmp_path):
    path = tmp_path / "dictionary.json"
    old = [
        {"heard": "to", "wanted": "tWo", "source": "learned", "mode": "always", "context": [], "count": 2, "rules": 2},
        {"heard": "9", "wanted": "9am", "source": "learned", "mode": "context", "context": ["at"], "count": 1, "rules": 2},
        {"heard": "skills", "wanted": "skillsets", "source": "learned", "mode": "always", "context": [], "count": 1, "rules": 2},
        {"heard": "Somato", "wanted": "Zomato", "source": "learned", "mode": "always", "context": [], "count": 1, "rules": 2},
        {"heard": "Cloud", "wanted": "Claude", "source": "learned", "mode": "always", "context": [], "count": 1, "rules": 2},
        {"heard": "to", "wanted": "two", "source": "manual", "mode": "always", "context": [], "count": 1, "rules": 2},
    ]
    old[-1]["heard"] = "tu"   # added by hand: never touched
    path.write_text(json.dumps(old), encoding="utf-8")
    d = Dictionary(path)
    assert d.apply("need to go at 9 with skills") == "need to go at 9 with skills"
    assert d.apply("Somato and Cloud and tu") == "Zomato and Claude and two"
    assert [e["heard"] for e in d.not_applied()] == ["skills"]
    assert Dictionary(path).entries == d.entries   # migrates once


def test_card_text_says_what_happened(tmp_path):
    d = fresh(tmp_path)
    assert describe(d.learn("cloud", "Claude", [], "manual")) == ("Added to dictionary", "Claude")
    verb, obj = describe(d.learn("patch", "batch", []))
    assert verb == "Not added yet" and "batch" in obj and "once more" in obj
    assert "2 more times" in describe(d.learn("New", "Nuvo", ["health"]))[1]
