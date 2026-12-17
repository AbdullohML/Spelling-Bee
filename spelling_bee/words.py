"""Pure spelling safety checks shared by entry and projection."""

from __future__ import annotations

import re
import unicodedata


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
