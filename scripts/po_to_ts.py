"""Write web/src/i18n/catalog.<lang>.ts from each locales/<lang>/messages.po.

Keys are kept. A plural message becomes one key per CLDR plural category the
language has (`key_one`, `key_few`, ...), with `{n}` renamed `{count}`;
Polish's `other` (fractions) takes its `many` text. Comments above a message
are kept as `//` comments. Rerun after a change to a .po file.

    uv run python scripts/po_to_ts.py
"""

import json
from pathlib import Path

from babel import Locale
from babel.messages.pofile import read_po

from gtfs_zone_timetable_sites import i18n
from gtfs_zone_timetable_sites.i18n import FALLBACK, LOCALES_DIR
from gtfs_zone_timetable_sites.messages import compile_catalogs

OUT = Path(__file__).parent.parent / "web" / "src" / "i18n"
CATEGORIES = ("zero", "one", "two", "few", "many", "other")
# Counts that reach every CLDR plural category of the UI languages.
PLURAL_SAMPLES = (*range(200), 1000, 1_000_000)


def quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def plural_forms(locale: str, key: str) -> dict[str, str]:
    """A plural key's text by CLDR category ('one', 'other', ...), as
    `Intl.PluralRules` names them."""
    rule = Locale.parse(locale).plural_form
    forms: dict[str, str] = {}
    for n in PLURAL_SAMPLES:
        forms.setdefault(rule(n), i18n.message(locale, key, n))
    return forms


def entries(lang: str) -> list[tuple[list[str], str, str]]:
    """(comments, key, text) for every message of `lang`, in file order."""
    with (LOCALES_DIR / lang / "LC_MESSAGES" / "messages.po").open("rb") as f:
        catalog = read_po(f, locale=lang)
    out = []
    for message in catalog:
        if not message.id:
            continue
        comments = list(message.user_comments)
        if isinstance(message.id, tuple):
            key = message.id[0]
            forms = plural_forms(lang, key)
            if "other" not in forms:
                forms["other"] = forms["many"]
            for category in CATEGORIES:
                if category in forms:
                    text = forms[category].replace("{n}", "{count}")
                    out.append((comments, f"{key}_{category}", text))
                    comments = []
        elif message.id.rpartition("_")[2] in CATEGORIES:
            raise ValueError(f"{message.id}: a plain key with a plural suffix")
        else:
            out.append((comments, message.id, message.string))
    return out


def module(lang: str) -> str:
    lines = [
        f"// Made from locales/{lang}/LC_MESSAGES/messages.po by scripts/po_to_ts.py.",
    ]
    if lang == FALLBACK:
        lines.append("export const en = {")
    else:
        lines += [
            "import type { Translation } from 'gtfs-zone-web-common/i18n/index';",
            "import type { en } from './catalog.en';",
            "",
            f"export const {lang}: Translation<typeof en> = {{",
        ]
    for comments, key, text in entries(lang):
        lines += [f"  // {c}" for c in comments]
        lines.append(f"  {quoted(key)}: {quoted(text)},")
    lines.append("} as const;" if lang == FALLBACK else "};")
    return "\n".join(lines) + "\n"


def main() -> None:
    compile_catalogs()
    OUT.mkdir(parents=True, exist_ok=True)
    for path in sorted(LOCALES_DIR.iterdir()):
        if path.is_dir():
            (OUT / f"catalog.{path.name}.ts").write_text(module(path.name))


if __name__ == "__main__":
    main()
