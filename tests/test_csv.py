"""CSV validation, Unicode round trips, and failed import behavior."""

from pathlib import Path

import pytest

from spelling_bee.csv_io import HEADER, read_csv, write_csv
from spelling_bee.storage import StorageError, Store
from spelling_bee.words import WordDraft, WordValidationError, normalize, validate_word


def draft(english="apple"):
    return WordDraft(english, 1, 'A fruit, often red', "красный плод", "Она сказала: «Возьми плод, пожалуйста».")


def test_word_validation_and_duplicate_normalization():
    levels = {"easy": 1}
    fields = {"english": "  Mother-in-law  ", "difficulty": "Easy", "definition_en": "A spouse's mother",
              "translation_ru": "свекровь", "example_ru": "Она встретила свекровь."}
    assert validate_word(fields, levels).english == "Mother-in-law"
    assert normalize("  APPLE  ") == normalize("apple")
    for key, value in (("english", "two words"), ("difficulty", "Unknown"),
                       ("translation_ru", "not Russian"), ("definition_en", "mother-in-law")):
        broken = fields | {key: value}
        with pytest.raises(WordValidationError):
            validate_word(broken, levels)


def test_utf8_csv_round_trip_and_bom(tmp_path):
    with Store(tmp_path / "profile") as store:
        store.initialize((draft(),))
        destination = tmp_path / "слова.csv"
        write_csv(destination, store.list_words(), {1: "Easy"})
        assert destination.read_bytes().startswith(b"\xef\xbb\xbf")
        report = read_csv(destination, {"easy": 1})
        assert report.valid and report.drafts == (draft(),)
        with pytest.raises(FileExistsError):
            write_csv(destination, store.list_words(), {1: "Easy"})
        with Store(tmp_path / "import") as target:
            target.initialize()
            target.insert_batch(report.drafts)
            assert target.list_words()[0].example_ru == draft().example_ru


def test_bad_csv_reports_row_errors_without_import(tmp_path):
    source = tmp_path / "bad.csv"
    source.write_text(','.join(HEADER) + '\napple,Easy,Fruit,плод,Она ела плод.\nAPPLE,Easy,Fruit,плод,Она ела плод.\n', encoding="utf-8")
    report = read_csv(source, {"easy": 1})
    assert not report.valid and report.errors[0].line == 3 and not report.drafts
    with Store(tmp_path / "profile") as store:
        store.initialize()
        if report.valid:
            store.insert_batch(report.drafts)
        assert not store.list_words()
        valid = read_csv(source, {"easy": 1}, {"apple"})
        assert not valid.valid and valid.errors[0].field == "english"
    source.write_bytes(b'english,difficulty,definition_en,translation_ru,example_ru\n\xff')
    assert read_csv(source, {"easy": 1}).errors[0].field == "encoding"
    source.write_text('bad,header\n', encoding="utf-8")
    assert read_csv(source, {"easy": 1}).errors[0].field == "header"
    source.write_text(','.join(HEADER) + '\n"unterminated,Easy,Fruit,плод,текст', encoding="utf-8")
    assert read_csv(source, {"easy": 1}).errors[0].field == "row"


def test_export_failure_preserves_destination(tmp_path):
    path = tmp_path / "words.csv"
    path.write_text("original", encoding="utf-8")
    with Store(tmp_path / "profile") as store:
        store.initialize((draft(),))
        with pytest.raises(KeyError):
            write_csv(path, store.list_words(), {}, overwrite=True)
    assert path.read_text(encoding="utf-8") == "original"
