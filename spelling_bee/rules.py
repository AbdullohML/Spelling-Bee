"""Pure elimination rules with irreversible word consumption."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from typing import Mapping, Protocol

from .models import (Cancel, Config, Decision, End, Finish, Grade, HideAll, Hint,
                     Outcome, OutcomeKind, Refill, Replace, Session, SetHint,
                     Status, Turn, Undo, UndoFrame)


class RuleError(ValueError):
    """An action or setup violates competition rules."""


class Shuffler(Protocol):
    def shuffle(self, sequence: list[int]) -> None: ...


def validate_config(config: Config) -> None:
    if len(config.players) < 2 or not config.round_levels:
        raise RuleError("At least two competitors and one round are required")
    if any(p.id != index or not p.name.strip() for index, p in enumerate(config.players, 1)):
        raise RuleError("Players need numbered IDs and nonblank names")
    names = [p.name.strip().casefold() for p in config.players]
    if len(names) != len(set(names)):
        raise RuleError("Competitor names must be unique")
    if any(not isinstance(level, int) or level <= 0 for level in config.round_levels):
        raise RuleError("Every round needs a valid difficulty")


def shortages(config: Config, counts: Mapping[int, int]) -> dict[int, int]:
    validate_config(config)
    needed = Counter(config.round_levels)
    return {level: max(0, len(config.players) * rounds - counts.get(level, 0))
            for level, rounds in needed.items() if len(config.players) * rounds > counts.get(level, 0)}


def _draw(session: Session) -> Session:
    level = session.config.round_levels[session.turn.round_index]
    pools = dict(session.pools)
    pool = pools[level]
    if not pool:
        return replace(session, status=Status.NEEDS_WORDS, turn=replace(session.turn, word_id=None))
    word_id = pool[-1]
    pools[level] = pool[:-1]
    return replace(session, pools=tuple(sorted(pools.items())), used=session.used + (word_id,),
                   turn=replace(session.turn, word_id=word_id), status=Status.PLAYING)


def start(config: Config, ids_by_level: Mapping[int, tuple[int, ...] | list[int]], rng: Shuffler) -> Session:
    validate_config(config)
    levels = set(config.round_levels)
    if any(level not in ids_by_level for level in levels):
        raise RuleError("Unknown difficulty level")
    all_ids = [word_id for ids in ids_by_level.values() for word_id in ids]
    if any(not isinstance(i, int) or i <= 0 for i in all_ids) or len(all_ids) != len(set(all_ids)):
        raise RuleError("Word IDs must be unique positive integers")
    deficit = shortages(config, {level: len(ids_by_level[level]) for level in levels})
    if deficit:
        raise RuleError(f"Insufficient words by level: {deficit}")
    pools = []
    for level in sorted(levels):
        ids = sorted(ids_by_level[level])
        rng.shuffle(ids)
        pools.append((level, tuple(ids)))
    turn = Turn(0, tuple(p.id for p in config.players), 0, (), (), None)
    return _draw(Session(config, turn, tuple(pools), ()))


def apply(session: Session, action: object) -> Session:
    if isinstance(action, Undo):
        if session.status not in (Status.PLAYING, Status.NEEDS_WORDS, Status.RESULTS) or session.undo is None:
            raise RuleError("No judging decision to undo")
        return replace(session, turn=session.undo.turn, decisions=session.decisions[:session.undo.decision_count],
                       undo=None, revealed=frozenset(), outcome=None, status=Status.PLAYING)
    if isinstance(action, Finish):
        if session.status != Status.RESULTS:
            raise RuleError("Results are not ready")
        return replace(session, status=Status.CLOSED, undo=None, revealed=frozenset())
    if isinstance(action, (End, Cancel)):
        if session.status not in (Status.PLAYING, Status.NEEDS_WORDS):
            raise RuleError("Competition is not active")
        if isinstance(action, Cancel):
            return replace(session, status=Status.CANCELLED, undo=None, revealed=frozenset())
        return replace(session, status=Status.RESULTS, undo=None, revealed=frozenset(),
                       outcome=Outcome(OutcomeKind.INCOMPLETE, tuple(p.id for p in session.config.players
                                                                       if p.id not in {x[0] for x in session.turn.eliminated})))
    if isinstance(action, HideAll):
        if session.status not in (Status.PLAYING, Status.NEEDS_WORDS):
            raise RuleError("Competition is not active")
        return replace(session, revealed=frozenset())
    if isinstance(action, Refill):
        if session.status != Status.NEEDS_WORDS:
            raise RuleError("No word shortage is pending")
        level = session.config.round_levels[session.turn.round_index]
        if action.level_id != level or action.word_id <= 0 or action.word_id in session.used or any(action.word_id in ids for _, ids in session.pools):
            raise RuleError("Replacement must be a new word at the required difficulty")
        return replace(session, turn=replace(session.turn, word_id=action.word_id),
                       used=session.used + (action.word_id,), revealed=frozenset(), status=Status.PLAYING)
    if session.status != Status.PLAYING or session.turn.word_id is None:
        raise RuleError("No current word")
    if isinstance(action, SetHint):
        if not isinstance(action.kind, Hint):
            raise RuleError("Unknown hint")
        hints = session.revealed | {action.kind} if action.visible else session.revealed - {action.kind}
        return replace(session, revealed=frozenset(hints))
    if isinstance(action, Replace):
        level = session.config.round_levels[session.turn.round_index]
        future = session.config.round_levels[session.turn.round_index + 1:].count(level)
        reserve = len(session.turn.starters) - session.turn.cursor - 1 + session.remaining_count * future
        if len(dict(session.pools)[level]) <= reserve:
            raise RuleError("No spare word is available without using a future turn's word")
        return _draw(replace(session, revealed=frozenset()))
    if isinstance(action, Grade):
        turn = session.turn
        player_id = session.current_player_id
        assert player_id is not None
        frame = UndoFrame(turn, len(session.decisions))
        qualified = turn.qualified + (player_id,) if action.correct else turn.qualified
        eliminated = turn.eliminated if action.correct else turn.eliminated + ((player_id, turn.round_index),)
        next_turn = replace(turn, cursor=turn.cursor + 1, qualified=qualified, eliminated=eliminated, word_id=None)
        result = replace(session, turn=next_turn, decisions=session.decisions + (Decision(turn.round_index, player_id, turn.word_id, action.correct),),
                         undo=frame, revealed=frozenset())
        if next_turn.cursor < len(next_turn.starters):
            return _draw(result)
        if len(qualified) == 0:
            outcome = Outcome(OutcomeKind.NONE, ())
        elif len(qualified) == 1:
            outcome = Outcome(OutcomeKind.WINNER, qualified)
        elif turn.round_index == len(session.config.round_levels) - 1:
            outcome = Outcome(OutcomeKind.SHARED, qualified)
        else:
            next_turn = Turn(turn.round_index + 1, qualified, 0, (), eliminated, None)
            return _draw(replace(result, turn=next_turn))
        return replace(result, status=Status.RESULTS, outcome=outcome)
    raise RuleError("Unknown competition action")
