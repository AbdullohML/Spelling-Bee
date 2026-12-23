"""UTF-8 CSV interchange without database or UI dependencies."""

from __future__ import annotations

import csv
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from .models import Word
from .words import WordDraft, WordValidationError, normalize, validate_word

HEADER = ("english", "difficulty", "definition_en", "translation_ru", "example_ru")


@dataclass(frozen=True)
class RowError:
    line: int
    field: str
    message: str


@dataclass(frozen=True)
class ImportReport:
    drafts: tuple[WordDraft, ...]
    errors: tuple[RowError, ...]

    @property
    def valid(self) -> bool:
        return not self.errors


def read_csv(path: Path, levels: Mapping[str, int], existing_keys: set[str] | frozenset[str] = frozenset()) -> ImportReport:
    drafts: list[WordDraft] = []
    errors: list[RowError] = []
    seen = set(existing_keys)
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, strict=True)
            try:
                header = next(reader)
            except StopIteration:
                return ImportReport((), (RowError(1, "header", "CSV is empty"),))
            if tuple(header) != HEADER:
                return ImportReport((), (RowError(1, "header", f"Expected columns: {', '.join(HEADER)}"),))
            for row in reader:
                line = reader.line_num
                if len(row) != len(HEADER):
                    errors.append(RowError(line, "row", f"Expected {len(HEADER)} columns, found {len(row)}"))
                    continue
                try:
                    draft = validate_word(dict(zip(HEADER, row)), levels)
                    key = normalize(draft.english)
                    if key in seen:
                        errors.append(RowError(line, "english", "Duplicate word in CSV or catalog"))
                        continue
                    seen.add(key)
                    drafts.append(draft)
                except WordValidationError as exc:
                    errors.append(RowError(line, exc.field, str(exc)))
    except UnicodeError:
        return ImportReport((), (RowError(1, "encoding", "Read as UTF-8 CSV and try again"),))
    except csv.Error as exc:
        errors.append(RowError(reader.line_num, "row", f"Malformed CSV: {exc}"))
    return ImportReport(tuple(drafts) if not errors else (), tuple(errors))


def write_csv(path: Path, words: Sequence[Word], levels: Mapping[int, str], *, overwrite: bool = False) -> None:
    destination = Path(path)
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="", dir=destination.parent,
                                         prefix=".spelling-bee-", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            writer = csv.writer(output)
            writer.writerow(HEADER)
            for word in words:
                writer.writerow((word.english, levels[word.level_id], word.definition_en,
                                 word.translation_ru, word.example_ru))
            output.flush()
            os.fsync(output.fileno())
        if destination.exists() and not overwrite:
            raise FileExistsError(destination)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
