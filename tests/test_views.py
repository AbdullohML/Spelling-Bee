"""Student projection must remain answer-free."""

from dataclasses import fields

import pytest

from spelling_bee.models import Config, Grade, Hint, Player, SetHint, Word
from spelling_bee.rules import apply, start
from spelling_bee.views import judge_view, student_view
from spelling_bee.words import normalize, safe_hint


class NoShuffle:
    def shuffle(self, sequence):
        sequence.reverse()


def setup():
    cfg = Config((Player(1, "Apple"), Player(2, "Boris")), (1,))
    session = start(cfg, {1: (1, 2)}, NoShuffle())
    word = Word(1, "apple", 1, "A round fruit", "яблоко", "Она съела яблоко.")
    return session, word


def test_student_allowlist_and_independent_hints():
    s, word = setup()
    assert judge_view(s, word).word == word
    assert "word" not in {f.name for f in fields(student_view(s, word))}
    for mask in range(8):
        current = s
        for index, hint in enumerate(Hint):
            current = apply(current, SetHint(hint, bool(mask & (1 << index))))
        view = student_view(current, word)
        assert view.competitor_label == "1"
        assert (view.definition_en is not None) == bool(mask & 1)
        assert (view.translation_ru is not None) == bool(mask & 2)
        assert (view.example_ru is not None) == bool(mask & 4)
        assert "apple" not in repr(view).casefold()
    next_turn = apply(current, Grade(True))
    assert not next_turn.revealed and student_view(next_turn, Word(2, "pear", 1, "Fruit", "груша", "Она ест грушу.")).definition_en is None


def test_unsafe_hints_suppressed_and_wrong_word_rejected():
    s, word = setup()
    unsafe = Word(1, "apple", 1, "APPLE!", "a-p-p-l-e", "A nice apple.")
    current = s
    for hint in Hint:
        current = apply(current, SetHint(hint, True))
    view = student_view(current, unsafe)
    assert (view.definition_en, view.translation_ru, view.example_ru) == (None, None, None)
    assert judge_view(current, unsafe).word == unsafe
    with pytest.raises(ValueError):
        student_view(s, Word(99, "pear", 1, "Fruit", "груша", "Текст"))


def test_spelling_checks():
    assert normalize("  APPLE   pie ’ ") == "apple pie '"
    assert not safe_hint("apple", "APPLE!")
    assert not safe_hint("apple", "a-p-p-l-e")
    assert not safe_hint("apple", "pineapple")
    assert not safe_hint("cat", "C-A-T")
    assert safe_hint("apple", "A round fruit")
