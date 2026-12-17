"""Immutable records shared by rules and presentation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Hint(str, Enum):
    DEFINITION = "definition"
    TRANSLATION = "translation"
    EXAMPLE = "example"


class Status(str, Enum):
    PLAYING = "playing"
    NEEDS_WORDS = "needs_words"
    RESULTS = "results"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class OutcomeKind(str, Enum):
    WINNER = "winner"
    SHARED = "shared"
    NONE = "none"
    INCOMPLETE = "incomplete"


@dataclass(frozen=True)
class Word:
    id: int
    english: str
    level_id: int
    definition_en: str
    translation_ru: str
    example_ru: str
    audio_key: str | None = None


@dataclass(frozen=True)
class Player:
    id: int
    name: str


@dataclass(frozen=True)
class Config:
    players: tuple[Player, ...]
    round_levels: tuple[int, ...]


@dataclass(frozen=True)
class Decision:
    round_index: int
    player_id: int
    word_id: int
    correct: bool


@dataclass(frozen=True)
class Outcome:
    kind: OutcomeKind
    player_ids: tuple[int, ...]


@dataclass(frozen=True)
class Turn:
    round_index: int
    starters: tuple[int, ...]
    cursor: int
    qualified: tuple[int, ...]
    eliminated: tuple[tuple[int, int], ...]
    word_id: int | None


@dataclass(frozen=True)
class UndoFrame:
    turn: Turn
    decision_count: int


@dataclass(frozen=True)
class Session:
    config: Config
    turn: Turn
    pools: tuple[tuple[int, tuple[int, ...]], ...]
    used: tuple[int, ...]
    decisions: tuple[Decision, ...] = ()
    undo: UndoFrame | None = None
    revealed: frozenset[Hint] = frozenset()
    outcome: Outcome | None = None
    status: Status = Status.PLAYING

    @property
    def current_player_id(self) -> int | None:
        return self.turn.starters[self.turn.cursor] if self.turn.cursor < len(self.turn.starters) else None

    @property
    def remaining_count(self) -> int:
        return len(self.turn.qualified) + len(self.turn.starters) - self.turn.cursor


@dataclass(frozen=True)
class Grade:
    correct: bool


@dataclass(frozen=True)
class SetHint:
    kind: Hint
    visible: bool


@dataclass(frozen=True)
class Replace:
    pass


@dataclass(frozen=True)
class Undo:
    pass


@dataclass(frozen=True)
class Refill:
    word_id: int
    level_id: int


@dataclass(frozen=True)
class HideAll:
    pass


@dataclass(frozen=True)
class End:
    pass


@dataclass(frozen=True)
class Cancel:
    pass


@dataclass(frozen=True)
class Finish:
    pass
