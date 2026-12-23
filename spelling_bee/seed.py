"""Reviewed first-run word catalog loaded from the bundled CSV."""

from __future__ import annotations

from collections import Counter

from .app import resource_path
from .csv_io import read_csv
from .words import WordDraft


def starter_words() -> tuple[WordDraft, ...]:
    """Load and validate the editorially reviewed starter catalog."""
    levels = {"easy": 1, "medium": 2, "hard": 3}
    report = read_csv(resource_path("words.csv"), levels)
    if not report.valid:
        details = "; ".join(f"line {error.line} {error.field}: {error.message}" for error in report.errors)
        raise RuntimeError(f"The bundled starter catalog is invalid: {details}")
    counts = Counter(draft.level_id for draft in report.drafts)
    if any(counts[level_id] < 30 for level_id in levels.values()):
        raise RuntimeError("The bundled starter catalog needs at least 30 words per level")
    return report.drafts
