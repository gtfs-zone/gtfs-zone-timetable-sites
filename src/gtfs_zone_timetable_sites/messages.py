"""Compiling the gettext catalogs' `.po` files to `.mo`."""

from pathlib import Path

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

from gtfs_zone_timetable_sites.i18n import DOMAIN, LOCALES_DIR


def po_paths() -> list[Path]:
    return sorted(LOCALES_DIR.glob(f"*/LC_MESSAGES/{DOMAIN}.po"))


def compile_catalogs(stale_only: bool = False) -> list[Path]:
    """Write each `.po` as `.mo` beside it; with `stale_only`, only those
    older than their `.po`. Returns the `.mo` files written."""
    written = []
    for po in po_paths():
        mo = po.with_suffix(".mo")
        if stale_only and mo.exists() and mo.stat().st_mtime >= po.stat().st_mtime:
            continue
        with po.open("rb") as file:
            catalog = read_po(file)
        with mo.open("wb") as file:
            write_mo(file, catalog)
        written.append(mo)
    return written
