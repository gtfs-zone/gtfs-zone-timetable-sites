from pathlib import Path

import pytest
from babel.messages.catalog import Catalog
from babel.messages.extract import extract_from_dir
from babel.messages.pofile import read_po

from gtfs_zone_timetable_sites import i18n
from gtfs_zone_timetable_sites.i18n import UI_LOCALES, join_and, t
from gtfs_zone_timetable_sites.messages import po_paths

PACKAGE = Path(i18n.__file__).parent


def messages(locale: str) -> list:
    path = i18n.LOCALES_DIR / locale / "LC_MESSAGES" / "messages.po"
    with path.open("rb") as file:
        return [m for m in read_po(file) if m.id]


def catalog(locale: str) -> dict[str, tuple[str, ...]]:
    """A locale's .po as msgid -> its forms (one, or one per plural form)."""
    return {
        m.id if isinstance(m.id, str) else m.id[0]: (
            (m.string,) if isinstance(m.string, str) else tuple(m.string)
        )
        for m in messages(locale)
    }


def plural_keys(locale: str) -> set[str]:
    return {m.id[0] for m in messages(locale) if m.pluralizable}


def test_every_locale_has_a_catalog():
    assert {p.parent.parent.name for p in po_paths()} == UI_LOCALES >= {"en", "fr"}


def test_every_msgid_is_in_every_catalog_and_translated():
    en = catalog("en")
    for locale in UI_LOCALES:
        entries = catalog(locale)
        assert set(entries) == set(en), locale
        plurals = plural_keys(locale)
        assert plurals == plural_keys("en"), locale
        nplurals = Catalog(locale=locale).num_plurals
        for key, forms in entries.items():
            assert all(forms), (locale, key)
            assert len(forms) == (nplurals if key in plurals else 1), (locale, key)


def test_every_python_key_is_in_the_catalog():
    # t(locale, key): the key is the second argument.
    keys = {
        message
        for _, _, message, _, _ in extract_from_dir(
            PACKAGE, [("**.py", "python")], keywords={"t": (2,)}
        )
    }
    assert keys and keys <= set(catalog("en"))


def test_placeholders_match_across_catalogs():
    def names(text: str) -> set[str]:
        return {part.split("}")[0] for part in text.split("{")[1:]}

    en = catalog("en")
    for locale in UI_LOCALES:
        for key, forms in catalog(locale).items():
            # A translation may leave out a value English uses, never add one.
            allowed = set().union(*map(names, en[key])) | {"modes_lower"}
            for text in forms:
                assert names(text) <= allowed, (locale, key)


def test_plural_pick():
    assert t("en", "route.trips", n=1) == "1 trip"
    assert t("en", "route.trips", n=0) == "0 trips"
    assert t("fr", "route.trips", n=0) == "0 départ"
    assert t("fr", "route.trips", n=2) == "2 départs"
    assert t("ja", "route.trips", n=3) == "3便"


def test_missing_french_key_falls_back_to_english(monkeypatch):
    french = i18n.translations("fr")
    monkeypatch.setattr(french, "_catalog", {})
    assert t("fr", "route.all_routes") == "All routes"
    assert t("fr", "route.trips", n=0) == "0 trips"


def test_unknown_key_raises():
    with pytest.raises(KeyError):
        t("en", "no.such.key")


def test_period_after_an_abbreviation_is_not_doubled():
    assert t("fr", "day.also_runs", dates="31 oct.") == "Aussi en service : 31 oct."
    assert t("fr", "day.also_runs", dates="2 mai") == "Aussi en service : 2 mai."


def test_lists_from_cldr():
    assert join_and(["A", "B"]) == "A and B"
    assert join_and(["A"]) == "A"
    assert join_and(["A", "B", "C"], "fr") == "A, B et C"
