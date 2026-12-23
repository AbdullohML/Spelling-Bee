"""First-run starter catalog is complete, valid, and never reseeded later."""

from collections import Counter

from spelling_bee.app import open_store
from spelling_bee.seed import starter_words
from spelling_bee.words import safe_hint, validate_word


def test_starter_catalog_has_thirty_reviewed_safe_words_per_level():
    drafts = starter_words()
    counts = Counter(draft.level_id for draft in drafts)
    assert all(counts[level_id] >= 30 for level_id in (1, 2, 3))
    assert len({draft.english.casefold() for draft in drafts}) == len(drafts)
    for draft in drafts:
        checked = validate_word({
            "english": draft.english,
            "level_id": draft.level_id,
            "definition_en": draft.definition_en,
            "translation_ru": draft.translation_ru,
            "example_ru": draft.example_ru,
        }, {1, 2, 3})
        assert checked == draft
        assert all(safe_hint(draft.english, hint) for hint in
                   (draft.definition_en, draft.translation_ru, draft.example_ru))


def test_empty_existing_profile_does_not_get_seeded_again(tmp_path):
    with open_store(tmp_path) as store:
        assert len(store.list_words()) == len(starter_words())
        for word in store.list_words():
            store.delete_word(word.id)
        assert store.list_words() == ()
    with open_store(tmp_path) as store:
        assert store.list_words() == ()
