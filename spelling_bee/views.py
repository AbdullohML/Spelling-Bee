"""Separate immutable, explicit payloads for judge and students."""

from __future__ import annotations

from dataclasses import dataclass

from .models import Hint, Outcome, Player, Session, Status, Word
from .words import safe_hint


@dataclass(frozen=True)
class StudentView:
    round_number: int
    round_total: int
    competitor_label: str | None
    remaining_count: int
    definition_en: str | None
    translation_ru: str | None
    example_ru: str | None
    outcome: Outcome | None


@dataclass(frozen=True)
class JudgeView:
    round_number: int
    round_total: int
    turn_number: int
    turn_total: int
    current_player: Player | None
    remaining_count: int
    word: Word | None
    qualified: tuple[Player, ...]
    pending: tuple[Player, ...]
    eliminated: tuple[Player, ...]
    elimination_rounds: tuple[tuple[Player, int], ...]
    revealed: frozenset[Hint]
    status: Status
    outcome: Outcome | None


def _current_word(session: Session, current_word: Word | None) -> Word | None:
    if session.status != Status.PLAYING:
        return None
    if current_word is None or current_word.id != session.turn.word_id:
        raise ValueError("The loaded word does not match the active session")
    if current_word.level_id != session.config.round_levels[session.turn.round_index]:
        raise ValueError("The loaded word has the wrong difficulty")
    return current_word


def judge_view(session: Session, current_word: Word | None) -> JudgeView:
    word = _current_word(session, current_word)
    players = {p.id: p for p in session.config.players}
    turn = session.turn
    return JudgeView(turn.round_index + 1, len(session.config.round_levels), turn.cursor + 1,
                     len(turn.starters), players.get(session.current_player_id), session.remaining_count,
                     word, tuple(players[i] for i in turn.qualified),
                     tuple(players[i] for i in turn.starters[turn.cursor:]),
                     tuple(players[i] for i, _ in turn.eliminated),
                     tuple((players[player_id], round_index + 1) for player_id, round_index in turn.eliminated),
                     session.revealed, session.status, session.outcome)


def student_view(session: Session, current_word: Word | None) -> StudentView:
    word = _current_word(session, current_word)
    current = session.current_player_id if word else None
    player = next((p for p in session.config.players if p.id == current), None)
    name = player.name if player else None
    if word and name and not safe_hint(word.english, name):
        name = str(current)
    if word and name and not safe_hint(word.english, name):
        name = None
    hints_are_safe = bool(word and safe_hint(word.english, " ".join((word.definition_en, word.translation_ru, word.example_ru))))
    def clue(kind: Hint, value: str) -> str | None:
        return value if word and hints_are_safe and kind in session.revealed and safe_hint(word.english, value) else None
    return StudentView(session.turn.round_index + 1, len(session.config.round_levels), name,
                       session.remaining_count,
                       clue(Hint.DEFINITION, word.definition_en) if word else None,
                       clue(Hint.TRANSLATION, word.translation_ru) if word else None,
                       clue(Hint.EXAMPLE, word.example_ru) if word else None,
                       session.outcome)
