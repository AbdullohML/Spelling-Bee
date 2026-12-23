"""Pure spelling safety checks shared by entry and projection."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from collections.abc import Mapping


class WordValidationError(ValueError):
    def __init__(self, field: str, message: str):
        self.field = field
        super().__init__(message)


@dataclass(frozen=True)
class WordDraft:
    english: str
    level_id: int
    definition_en: str
    translation_ru: str
    example_ru: str
    audio_key: str | None = None


def normalize(text: str) -> str:
    """Normalize comparison text while preserving words' display spelling elsewhere."""
    cleaned = unicodedata.normalize("NFKC", text).replace("’", "'").replace("‘", "'")
    cleaned = "".join(c for c in cleaned if unicodedata.category(c) != "Cf")
    return " ".join(cleaned.casefold().split())


def _letters(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", normalize(text))
    return "".join(c for c in decomposed if "a" <= c <= "z")


def safe_hint(answer: str, text: str) -> bool:
    """Reject visible answer spellings; semantic review remains editorial."""
    target = _letters(answer)
    if not target or not text.strip():
        return False
    normalized = normalize(text)
    words = re.findall(r"[a-z]+", normalized)
    if target in words:
        return False
    compact = _letters(text)
    if len(target) >= 4 and target in compact:
        return False
    if len(target) < 4:
        pattern = r"(?<![a-z])" + r"[^a-z]+".join(map(re.escape, target)) + r"(?![a-z])"
        if re.search(pattern, normalized):
            return False
    # Mixed-script tokens can make a Latin answer look deceptively similar.
    confusable = str.maketrans({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "к": "k", "м": "m", "т": "t", "в": "b", "н": "h"})
    for token in re.findall(r"[\w]+", normalized, re.UNICODE):
        if any("a" <= c <= "z" for c in token) and any("а" <= c <= "я" for c in token):
            if _letters(token.translate(confusable)) == target:
                return False
    return True


def validate_word(fields: Mapping[str, object], levels: Mapping[str, int] | set[int]) -> WordDraft:
    """Validate one word for editor, seed or import. Duplicate keys belong to storage."""
    def required(key: str) -> str:
        value = fields.get(key)
        if not isinstance(value, str) or not value.strip():
            raise WordValidationError(key, f"{key} is required")
        value = unicodedata.normalize("NFKC", value).strip()
        if any(unicodedata.category(c) in ("Cc", "Cf", "Cs") and c not in "\n\t" for c in value):
            raise WordValidationError(key, f"{key} contains a control character")
        return value

    english = required("english")
    if not re.fullmatch(r"[A-Za-z]+(?:[-'][A-Za-z]+)*", english.replace("’", "'")):
        raise WordValidationError("english", "Use one English word with optional internal hyphens or apostrophes")
    english = english.replace("’", "'")
    raw_level = fields.get("level_id", fields.get("difficulty"))
    if isinstance(levels, set):
        level_id = raw_level
    else:
        level_id = levels.get(str(raw_level).strip().casefold())
    if not isinstance(level_id, int) or level_id not in (levels if isinstance(levels, set) else levels.values()):
        raise WordValidationError("difficulty", "Choose a known difficulty level")
    definition = required("definition_en")
    if not re.search(r"[A-Za-z]", definition):
        raise WordValidationError("definition_en", "Definition needs English text")
    translation = required("translation_ru")
    example = required("example_ru")
    for key, value in (("translation_ru", translation), ("example_ru", example)):
        if not re.search(r"[А-Яа-яЁё]", value):
            raise WordValidationError(key, f"{key} needs Russian text")
    for key, value in (("definition_en", definition), ("translation_ru", translation), ("example_ru", example)):
        if not safe_hint(english, value):
            raise WordValidationError(key, f"{key} reveals the answer or is empty")
    if not safe_hint(english, " ".join((definition, translation, example))):
        raise WordValidationError("definition_en", "Combined hints reveal the answer")
    audio_key = fields.get("audio_key")
    if audio_key is not None and (not isinstance(audio_key, str) or not re.fullmatch(r"audio/[0-9a-f]{32}\.wav", audio_key)):
        raise WordValidationError("audio_key", "Audio key must be a local WAV filename")
    return WordDraft(english, level_id, definition, translation, example, audio_key)
