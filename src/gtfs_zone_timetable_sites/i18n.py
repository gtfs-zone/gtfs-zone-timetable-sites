"""The gettext catalogs and `t()`, for the text site data holds.

Catalogs live in `locales/<lang>/LC_MESSAGES/messages.po`, compiled to `.mo`.
Msgids are keys, msgstrs have `{var}` placeholders, and a key whose text
depends on a count is a plural message, picked by `n`. A key missing from a
locale's catalog falls back to English.
"""

import re
from collections.abc import Mapping, Sequence
from functools import cache
from gettext import GNUTranslations
from pathlib import Path

from babel.lists import format_list

LOCALES_DIR = Path(__file__).parent / "locales"
DOMAIN = "messages"
FALLBACK = "en"

# The UI languages: one directory per catalog under locales/.
UI_LOCALES = frozenset(p.name for p in LOCALES_DIR.iterdir() if p.is_dir())


@cache
def translations(locale: str) -> GNUTranslations:
    """The compiled catalog for `locale`, falling back to English."""
    path = LOCALES_DIR / locale / "LC_MESSAGES" / f"{DOMAIN}.mo"
    try:
        with path.open("rb") as file:
            catalog = GNUTranslations(file)
    except FileNotFoundError:
        raise FileNotFoundError(
            f"{path} missing: run `pnpm run build:mo` to compile the catalogs"
        ) from None
    if locale != FALLBACK:
        catalog.add_fallback(translations(FALLBACK))
    return catalog


def message(locale: str, key: str, n: int | None = None) -> str:
    """The raw text for `key`, the plural form for `n` when the key has
    plurals. Unknown keys raise KeyError."""
    catalog = translations(locale)
    if n is not None:
        text = catalog.ngettext(key, key, n)
        if text != key:
            return text
    text = catalog.gettext(key)
    if text == key:
        raise KeyError(key)
    return text


# A placeholder followed by a period, dropped when the value ends in one.
END_PERIOD = re.compile(r"\{(\w+)\}\.")


def text(locale: str, key: str, values: Mapping[str, object]) -> str:
    """The unfilled text for `key`: a value `n` picks the plural form, and a
    period after a value ending in one ('oct.') is dropped."""
    n = values.get("n")
    raw = message(locale, key, None if n is None else int(str(n)))
    return END_PERIOD.sub(
        lambda m: m[0][:-1] if str(values.get(m[1], "")).endswith(".") else m[0],
        raw,
    )


def t(locale: str, key: str, /, **values: object) -> str:
    """The text for `key` with `{var}` filled from `values`."""
    return text(locale, key, values).format(**values)


def join_and(items: Sequence[str], locale: str = "en") -> str:
    """'A', 'A and B', 'A, B, and C'."""
    return format_list(list(items), locale=locale)
