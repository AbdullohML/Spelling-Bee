"""Deterministic competition transition tests."""

import random
from dataclasses import FrozenInstanceError

import pytest

from spelling_bee.models import (Cancel, Config, End, Finish, Grade, HideAll, Hint,
                                 OutcomeKind, Player, Refill, Replace, SetHint,
                                 Status, Undo)
from spelling_bee.rules import RuleError, apply, shortages, start


class ReverseShuffle:
    def shuffle(self, sequence):
        sequence.reverse()


def config(names=("A", "B", "C"), levels=(1, 2)):
    return Config(tuple(Player(i, name) for i, name in enumerate(names, 1)), tuple(levels))


def game(names=("A", "B", "C"), levels=(1, 2), easy=6, hard=3):
    return start(config(names, levels), {1: tuple(range(1, easy + 1)),
                                         2: tuple(range(101, 101 + hard))}, ReverseShuffle())


def test_setup_and_capacity():
    assert shortages(config(levels=(1, 2, 1)), {1: 5, 2: 3}) == {1: 1}
    for bad in (config(("A",)), config(("A", "a")), config((" ", "B")), config(levels=()), config(levels=(0,))):
        with pytest.raises(RuleError):
            start(bad, {1: (1, 2)}, ReverseShuffle())
    with pytest.raises(RuleError):
        start(config(), {1: (1, 2, 3)}, ReverseShuffle())
    with pytest.raises(RuleError):
        start(config(levels=(1,)), {1: (1, 1, 2)}, ReverseShuffle())


@pytest.mark.parametrize("last,kind", [(False, OutcomeKind.NONE), (True, OutcomeKind.WINNER)])
def test_everyone_gets_turn_before_result(last, kind):
    s = game(levels=(1,), easy=3)
    s = apply(apply(s, Grade(False)), Grade(False))
    assert s.status == Status.PLAYING and s.current_player_id == 3
    s = apply(s, Grade(last))
    assert s.status == Status.RESULTS and s.outcome.kind == kind


def test_cross_round_undo_keeps_draws_consumed():
    s = game()
    for correct in (True, False, True):
        s = apply(s, Grade(correct))
    assert s.turn.round_index == 1 and s.current_player_id == 1 and s.turn.word_id == 101
    assert s.turn.eliminated == ((2, 0),)
    s = apply(s, Undo())
    assert s.turn.round_index == 0 and s.current_player_id == 3 and s.turn.word_id == 3
    assert 101 in s.used and 101 not in dict(s.pools)[2]
    s = apply(s, Grade(True))
    assert s.turn.word_id == 102
    restored = apply(s, Undo())
    with pytest.raises(RuleError):
        apply(restored, Undo())


def test_undo_can_create_shortage_then_refill():
    s = game(hard=3)
    for _ in range(3):
        s = apply(s, Grade(True))
    s = apply(s, Undo())
    s = apply(s, Grade(True))
    for _ in range(2):
        s = apply(s, Grade(True))
    assert s.status == Status.NEEDS_WORDS and s.current_player_id == 3
    with pytest.raises(RuleError):
        apply(s, Refill(101, 2))
    with pytest.raises(RuleError):
        apply(s, Refill(999, 1))
    s = apply(s, Refill(999, 2))
    assert s.status == Status.PLAYING and s.turn.word_id == 999
    assert len(s.used) == len(set(s.used))


def test_final_round_shared_undo_and_finish():
    s = game(names=("A", "B"), levels=(1,), easy=2)
    s = apply(apply(s, Grade(True)), Grade(True))
    assert s.outcome.kind == OutcomeKind.SHARED
    s = apply(s, Undo())
    assert s.current_player_id == 2 and s.turn.word_id == 2
    s = apply(s, Grade(False))
    assert s.outcome.kind == OutcomeKind.WINNER and s.outcome.player_ids == (1,)
    s = apply(s, Finish())
    assert s.status == Status.CLOSED
    with pytest.raises(RuleError):
        apply(s, Undo())


def test_replacement_reserves_words_and_resets_hints():
    s = game(names=("A", "B"), levels=(1,), easy=3)
    s = apply(apply(s, SetHint(Hint.DEFINITION, True)), SetHint(Hint.EXAMPLE, True))
    s = apply(s, Replace())
    assert s.turn.word_id == 2 and not s.revealed and s.used == (1, 2)
    with pytest.raises(RuleError):
        apply(s, Replace())
    assert apply(s, Grade(True)).turn.word_id == 3


def test_end_cancel_hint_toggles_and_unknown_actions():
    s = game(levels=(1,), easy=3)
    for kind in Hint:
        s = apply(s, SetHint(kind, True))
    assert s.revealed == frozenset(Hint)
    s = apply(s, SetHint(Hint.EXAMPLE, False))
    assert s.revealed == frozenset((Hint.DEFINITION, Hint.TRANSLATION))
    assert not apply(s, HideAll()).revealed
    assert apply(s, End()).outcome.kind == OutcomeKind.INCOMPLETE
    assert apply(s, Cancel()).status == Status.CANCELLED
    with pytest.raises(RuleError):
        apply(s, object())


def test_immutable_inputs_and_seeded_shuffle():
    cfg = config(levels=(1,))
    ids = {1: tuple(range(1, 7))}
    a = start(cfg, ids, random.Random(37))
    b = start(cfg, ids, random.Random(37))
    assert a == b and ids[1] == tuple(range(1, 7))
    old = a
    new = apply(a, Grade(True))
    assert old.turn.word_id != new.turn.word_id and old.used == (old.turn.word_id,)
    with pytest.raises(FrozenInstanceError):
        a.status = Status.CLOSED


@pytest.mark.parametrize("seed", range(20))
def test_random_games_preserve_partition_and_word_uniqueness(seed):
    rng = random.Random(seed)
    s = start(config(levels=(1, 2, 1)), {1: tuple(range(1, 10)), 2: tuple(range(101, 106))}, rng)
    while s.status == Status.PLAYING:
        turn = s.turn
        groups = (set(turn.qualified), {i for i, _ in turn.eliminated}, set(turn.starters[turn.cursor:]))
        assert len(set.union(*groups)) == 3
        assert all(not groups[i] & groups[j] for i in range(3) for j in range(i + 1, 3))
        assert s.remaining_count == len(groups[0]) + len(groups[2])
        assert len(s.used) == len(set(s.used))
        assert all(not (set(ids) & set(s.used)) for _, ids in s.pools)
        assert s.turn.word_id in s.used
        s = apply(s, Grade(bool(rng.randrange(2))))
    assert s.status == Status.RESULTS
    assert len(s.used) == len(set(s.used))
