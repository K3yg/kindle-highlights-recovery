"""Read highlights from the Kindle app for Windows, so no cable is needed.

Sync the Kindle over Wi-Fi, then open the Kindle app for Windows with the same
Amazon account and download the books: the app keeps the same annotation
database as the device (issue #2). Everything lives under

    %LocalAppData%\\Packages\\AMZNKindle.AmazonKindleReadingApp_<id>\\LocalState
        annotations\\internal\\amzn1.account.<ID>\\ksdk_annotation_v1.db
        Classic\\Content\\...          books, KFX files named .azw

The database is copied before reading, since the app may have it open. Books
are copied into a cache with a .kfx extension, which is what kfxlib expects.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from . import azw3
from .book import BOOK_EXTS
from .device import asins_in_name

PACKAGE_PREFIX = "AMZNKindle.AmazonKindleReadingApp_"
DB_RE = re.compile(r"ksdk_annotation_v\d+(\.db)?")


def folder() -> Path | None:
    """The app's LocalState folder, or None if the app isn't installed."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    packages = Path(base) / "Packages"
    try:
        candidates = sorted(packages.glob(PACKAGE_PREFIX + "*"))
    except OSError:
        return None
    for pkg in candidates:
        state = pkg / "LocalState"
        if state.is_dir():
            return state
    return None


def find_database(root: Path) -> Path | None:
    """Newest annotation database under the app's annotations folder."""
    base = root / "annotations"
    if not base.is_dir():
        return None
    dbs = [p for p in base.rglob("ksdk_annotation*") if p.is_file() and DB_RE.fullmatch(p.name)]
    return max(dbs, key=lambda p: p.stat().st_mtime) if dbs else None


def snapshot_database(db: Path, dest: Path) -> Path:
    """Copy the database (and its -wal/-shm files) so an open app can't get in the way."""
    dest.mkdir(parents=True, exist_ok=True)
    name = db.name if db.suffix == ".db" else db.name + ".db"
    target = dest / name
    for suffix in ("-wal", "-shm"):                # stale ones from an earlier copy
        (dest / (name + suffix)).unlink(missing_ok=True)
    shutil.copyfile(db, target)
    for suffix in ("-wal", "-shm"):
        side = db.with_name(db.name + suffix)
        if side.is_file():
            shutil.copyfile(side, dest / (name + suffix))
    return target


def book_files(root: Path) -> list[Path]:
    content = root / "Classic" / "Content"
    if not content.is_dir():
        return []
    return sorted(p for p in content.rglob("*") if p.is_file() and p.suffix.lower() in BOOK_EXTS)


def find_books(root: Path, asins: set[str]) -> dict[str, Path]:
    """Map ASIN -> book file: by the name first, then by the bytes inside."""
    files = book_files(root)
    found: dict[str, Path] = {}
    rest = []
    for f in files:
        rel = str(f.relative_to(root))
        hit = next((a for a in asins_in_name(rel) if a in asins and a not in found), None)
        if hit:
            found[hit] = f
        else:
            rest.append(f)
    for f in rest:
        wanted = asins - found.keys()
        if not wanted:
            break
        try:
            data = f.read_bytes()
        except OSError:
            continue
        for asin in wanted:
            if asin.encode("ascii") in data:
                found[asin] = f
                break
    return found


def prepare(book: Path, cache: Path) -> Path:
    """A readable copy of the book: MOBI/AZW3 as is, KFX copied as .kfx."""
    if azw3.is_mobi(book):
        return book
    cache.mkdir(parents=True, exist_ok=True)
    # The parent folder keeps apart books stored under the same file name.
    target = cache / f"{book.parent.name}-{book.stem}.kfx"
    src = book.stat()
    if not target.is_file() or target.stat().st_size != src.st_size \
            or target.stat().st_mtime < src.st_mtime:
        shutil.copyfile(book, target)
    return target
