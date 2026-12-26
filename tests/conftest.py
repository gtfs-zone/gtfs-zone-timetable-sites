import io
import zipfile
from pathlib import Path

import obstore
import pytest
from obstore.exceptions import GenericError
from obstore.store import MemoryStore

from gtfs_zone_timetable_sites.messages import compile_catalogs
from gtfs_zone_timetable_sites.pipeline.bucket import Bucket, BucketSettings


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, body in files.items():
            # A fixed timestamp, so the same files give the same zip bytes
            # (and sha256) whenever they are zipped.
            archive.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), body)
    return buffer.getvalue()


FIXTURES = Path(__file__).parent / "fixtures"


def fixture_files(name: str) -> dict[str, str]:
    """The text and GeoJSON files in tests/fixtures/<name>/ by file name."""
    return {
        path.name: path.read_text()
        for path in sorted((FIXTURES / name).iterdir())
        if path.suffix in (".txt", ".geojson")
    }


def fixture_zip(name: str) -> bytes:
    return make_zip(fixture_files(name))


def pytest_sessionstart() -> None:
    compile_catalogs()


class GarageBucket(Bucket):
    """A Bucket in memory. `requested` is every key asked to be deleted, and
    `denied` the keys whose deletion is refused."""

    def __init__(self) -> None:
        settings = BucketSettings("http://garage:3900", "b", "key", "secret", "garage")
        super().__init__(settings, store=MemoryStore())
        self.requested: list[str] = []
        self.denied: set[str] = set()


@pytest.fixture
def garage(monkeypatch) -> GarageBucket:
    """A bucket whose bulk delete answers as Garage's: every key it can delete
    is, then obstore raises the first key's error, NoSuchKey for a missing
    one."""
    bucket = GarageBucket()
    delete = obstore.delete

    def bulk_delete(store, keys):
        bucket.requested += keys
        errors = []
        for key in keys:
            if key in bucket.denied:
                errors.append((key, "Forbidden", "AccessDenied"))
            elif key not in bucket.list_keys():
                errors.append((key, "Key not found", "NoSuchKey"))
            else:
                delete(store, key)
        if errors:
            key, message, code = errors[0]
            raise GenericError(
                f"Generic S3 error: DeleteObjects request failed for key {key}: "
                f"{message} (code: {code})\n\nDebug source:\nGeneric {{}}"
            )

    monkeypatch.setattr(obstore, "delete", bulk_delete)
    return bucket
