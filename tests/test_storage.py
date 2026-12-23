"""On-disk transaction and recovery tests."""

import json
import sqlite3
from dataclasses import replace

import pytest

from spelling_bee.models import Config, Finish, Grade, Hint, Player, SetHint
from spelling_bee.rules import apply, start
from spelling_bee.storage import StorageError, Store
from spelling_bee.words import WordDraft


class IdentityDeal:
    def shuffle(self, values):
        values.reverse()


def draft(english="apple", level=1):
    return WordDraft(english, level, "A round fruit", "плод", "Она взяла плод.")


def test_first_run_seed_crud_and_reopen(tmp_path):
    with Store(tmp_path) as store:
        store.initialize((draft(), draft("pear", 2)))
        assert [x.name for x in store.list_levels()] == ["Easy", "Medium", "Hard"]
        assert len(store.list_words()) == 2
        assert [x.english for x in store.list_words("APP")] == ["apple"]
        assert {x.english for x in store.list_words("ПЛОД")} == {"apple", "pear"}
        assert [x.english for x in store.list_words(level_id=2)] == ["pear"]
        first = store.get_word(1)
        assert first is not None
        changed = store.save_word(draft("APPLE", 1), first.id)
        assert changed.id == first.id
        with pytest.raises(StorageError):
            store.save_word(draft("apple", 2))
        store.delete_word(1)
        store.delete_word(2)
        assert not store.list_words()
    with Store(tmp_path) as store:
        store.initialize((draft("banana"),))
        assert not store.list_words()  # Never reseed a previously emptied profile.
        assert store.save_word(draft("melon")).id > 2


def test_batch_rollback_and_invalid_seed(tmp_path):
    with Store(tmp_path) as store:
        store.initialize()
        with pytest.raises(StorageError):
            store.insert_batch((draft("apple"), draft("apple")))
        assert not store.list_words()
        with pytest.raises(Exception):
            store.insert_batch((draft("apple"), draft("pear", 99)))
        assert not store.list_words()
    failed_root = tmp_path / "failed"
    with pytest.raises(Exception):
        Store(failed_root).initialize((draft("apple"), draft("apple")))
    with sqlite3.connect(failed_root / "bee.sqlite3") as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name='words'").fetchone() is None


def test_migration_backup_and_newer_version(tmp_path):
    path = tmp_path / "bee.sqlite3"
    db = sqlite3.connect(path)
    try:
        db.execute("CREATE TABLE legacy_words(x INTEGER)")
    finally:
        db.close()
    with pytest.raises(StorageError):
        Store(tmp_path).initialize()
    path.unlink()
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA user_version=0")
    finally:
        db.close()
    with Store(tmp_path) as store:
        store.initialize()
    assert (tmp_path / "bee.pre-v1.sqlite3").exists()
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA user_version=99")
    finally:
        db.close()
    with pytest.raises(StorageError):
        Store(tmp_path).initialize()


def test_settings_and_corrupt_setting_fallback(tmp_path):
    with Store(tmp_path) as store:
        store.initialize()
        store.save_settings({"voice": "English", "rate": -0.25, "fullscreen": True})
        with pytest.raises(StorageError):
            store.save_settings({"rate": 4})
        with pytest.raises(StorageError):
            store.save_settings({"voice": " "})
        with store.connection:
            store.connection.execute("UPDATE settings SET value_json='not-json' WHERE key='voice'")
    with Store(tmp_path) as store:
        store.initialize()
        assert store.load_settings() == {"voice": "Auto", "rate": -0.25,
                                         "preferred_display": None, "fullscreen": True}


def test_edit_keeps_override_when_omitted_and_drops_on_spelling_change(tmp_path):
    with Store(tmp_path) as store:
        store.initialize()
        audio_key = "audio/0123456789abcdef0123456789abcdef.wav"
        word = store.save_word(WordDraft("apple", 1, "A round fruit", "плод", "Она взяла плод.", audio_key))
        updated = store.save_word({"english": "Apple", "level_id": 1, "definition_en": "A round fruit",
                                   "translation_ru": "плод", "example_ru": "Она взяла плод."}, word.id)
        assert updated.audio_key == audio_key
        renamed = store.save_word({"english": "pear", "level_id": 1, "definition_en": "A green fruit",
                                   "translation_ru": "груша", "example_ru": "Она ела грушу."}, word.id)
        assert renamed.audio_key is None


def test_session_round_trip_revision_and_undo(tmp_path):
    with Store(tmp_path) as store:
        store.initialize((draft("apple"), draft("pear")))
        config = Config((Player(1, "Аня"), Player(2, "Борис")), (1,))
        state = start(config, store.ids_by_level(), IdentityDeal())
        saved = store.save_session(state, None)
        assert saved.revision == 1
        with pytest.raises(StorageError):
            store.save_word(draft("melon"))
        state = apply(state, SetHint(Hint.DEFINITION, True))
        saved = store.save_session(state, saved.revision, saved.id)
        state = apply(state, Grade(True))
        saved = store.save_session(state, saved.revision, saved.id)
        with pytest.raises(StorageError):
            store.save_session(state, saved.revision - 1, saved.id)
    with Store(tmp_path) as store:
        store.initialize()
        loaded = store.load_open()
        assert loaded == saved
        assert loaded.session.undo is not None
        assert loaded.session.config.players[0].name == "Аня"
        closed = store.save_session(apply(apply(loaded.session, Grade(False)), Finish()), loaded.revision, loaded.id)
        assert closed.revision == 4 and store.load_open() is None


def test_failed_save_does_not_replace_good_state(tmp_path):
    with Store(tmp_path) as store:
        store.initialize((draft("apple"), draft("pear")))
        state = start(Config((Player(1, "A"), Player(2, "B")), (1,)), store.ids_by_level(), IdentityDeal())
        saved = store.save_session(state, None)
        bad = replace(state, used=())
        with pytest.raises(StorageError):
            store.save_session(bad, saved.revision, saved.id)
        assert store.load_open() == saved
        with store.connection:
            store.connection.execute("UPDATE sessions SET payload_json=? WHERE id=?", (json.dumps({}), saved.id))
        with pytest.raises(StorageError):
            store.load_open()


def test_atomic_refill_after_undo_shortage(tmp_path):
    with Store(tmp_path) as store:
        store.initialize((draft("apple"), draft("pear")))
        state = start(Config((Player(1, "A"), Player(2, "B")), (1,)), store.ids_by_level(), IdentityDeal())
        saved = store.save_session(state, None)
        state = apply(state, Grade(True))
        saved = store.save_session(state, saved.revision, saved.id)
        state = apply(state, Grade(True))
        saved = store.save_session(state, saved.revision, saved.id)
        assert state.status.value == "results"
        # Consume the only next-turn word by undoing and regrading the first player.
        from spelling_bee.models import Undo
        state = apply(state, Undo())
        saved = store.save_session(state, saved.revision, saved.id)
        # End-to-end atomic refill is exercised with a valid shortage snapshot.
        from dataclasses import replace as dc_replace
        from spelling_bee.models import Status, Turn
        shortage = dc_replace(state, status=Status.NEEDS_WORDS,
                              turn=dc_replace(state.turn, word_id=None))
        saved = store.save_session(shortage, saved.revision, saved.id)
        before = store.list_words()
        with pytest.raises(Exception):
            store.refill_session(draft("melon", 2), saved.revision, saved.id)
        assert store.list_words() == before and store.load_open() == saved
        refilled = store.refill_session(draft("melon"), saved.revision, saved.id)
        assert refilled.session.turn.word_id == 3 and store.get_word(3).english == "melon"
