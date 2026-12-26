"""The site data bucket over the S3 API."""

from __future__ import annotations

import logging
import os
import tempfile
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, BinaryIO

import obstore
from obstore.exceptions import GenericError

if TYPE_CHECKING:
    from datetime import datetime

    from gtfs_zone_feed_fetch.localities import Localities
    from obstore.store import ObjectStore

log = logging.getLogger(__name__)

# Data refreshes daily, so browsers may keep it only briefly.
CACHE_CONTROL = "public, max-age=600"
# Objects named by their content never change.
IMMUTABLE = "public, max-age=31536000, immutable"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".xml": "application/xml",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".pmtiles": "application/vnd.pmtiles",
    ".woff2": "font/woff2",
}


@dataclass(frozen=True)
class BucketSettings:
    endpoint: str
    bucket: str
    access_key: str
    secret_key: str
    region: str

    @classmethod
    def from_env(cls) -> BucketSettings:
        return cls(
            endpoint=os.environ["S3_ENDPOINT"],
            bucket=os.environ.get("S3_BUCKET", "globe.gtfs.zone"),
            access_key=os.environ["S3_ACCESS_KEY"],
            secret_key=os.environ["S3_SECRET_KEY"],
            region=os.environ.get("S3_REGION", "garage"),
        )

    @classmethod
    def zips_from_env(cls) -> BucketSettings | None:
        """The schedule bucket feed-catalog writes, read with the `ZIPS_S3_*`
        keys, or None when `ZIPS_S3_ENDPOINT` is unset."""
        endpoint = os.environ.get("ZIPS_S3_ENDPOINT", "")
        if not endpoint:
            return None
        return cls(
            endpoint=endpoint,
            bucket=os.environ.get("ZIPS_S3_BUCKET", "gtfs-zips"),
            access_key=os.environ["ZIPS_S3_ACCESS_KEY"],
            secret_key=os.environ["ZIPS_S3_SECRET_KEY"],
            region=os.environ.get("ZIPS_S3_REGION", "garage"),
        )


def localities_from_env() -> Localities | None:
    """The locality file at `TIMETABLE_SITES_LOCALITIES` (`<bucket>/<key>`),
    read over S3 with the schedule bucket's `ZIPS_S3_*` endpoint and keys, or
    None when unset."""
    path = os.environ.get("TIMETABLE_SITES_LOCALITIES", "")
    if not path:
        return None
    from gtfs_zone_feed_fetch.localities import Localities

    return Localities.s3(
        path,
        os.environ["ZIPS_S3_ENDPOINT"],
        os.environ["ZIPS_S3_ACCESS_KEY"],
        os.environ["ZIPS_S3_SECRET_KEY"],
        os.environ.get("ZIPS_S3_REGION", "garage"),
    )


def s3_store(settings: BucketSettings) -> ObjectStore:
    from obstore.store import S3Store

    return S3Store(
        settings.bucket,
        endpoint=settings.endpoint,
        region=settings.region,
        access_key_id=settings.access_key,
        secret_access_key=settings.secret_key,
        # Garage serves every bucket from one host, so the bucket goes in the
        # path.
        virtual_hosted_style_request=False,
        client_options={
            "allow_http": settings.endpoint.startswith("http://"),
            "timeout": "120s",
        },
    )


def attributes(key: str, cache_control: str = CACHE_CONTROL) -> dict[str, str]:
    return {
        "Content-Type": CONTENT_TYPES.get(
            PurePosixPath(key).suffix, "application/octet-stream"
        ),
        "Cache-Control": cache_control,
    }


def no_such_key(error: GenericError) -> bool:
    """Whether a bulk delete failed on a key that is not there. obstore gives
    the S3 code only at the end of its message's first line."""
    return str(error).partition("\n")[0].endswith("(code: NoSuchKey)")


class Bucket:
    """list_keys / stat / get / put / delete against one bucket, or against `store`."""

    def __init__(
        self, settings: BucketSettings, store: ObjectStore | None = None
    ) -> None:
        self.name = settings.bucket
        self._store = store if store is not None else s3_store(settings)

    def list_keys(self, prefix: str = "") -> set[str]:
        return {
            meta["path"]
            for batch in obstore.list(self._store, prefix=prefix or None)
            for meta in batch
        }

    def stat(self, key: str) -> tuple[int, datetime] | None:
        """The object's size and when it was last written, or None when there
        is no such key."""
        try:
            meta = obstore.head(self._store, key)
        except FileNotFoundError:
            return None
        return meta["size"], meta["last_modified"]

    def get(self, key: str) -> bytes | None:
        """The object's body, or None when there is no such key."""
        try:
            return bytes(obstore.get(self._store, key).bytes())
        except FileNotFoundError:
            return None

    def open(self, key: str) -> BinaryIO | None:
        """The object's body streamed to a temporary file the caller closes,
        or None when there is no such key."""
        try:
            result = obstore.get(self._store, key)
        except FileNotFoundError:
            return None
        # Closed here only when the read fails.
        with ExitStack() as stack:
            body = stack.enter_context(tempfile.TemporaryFile())
            for chunk in result:
                body.write(chunk)
            stack.pop_all()
        body.seek(0)
        return body

    def put(self, key: str, body: bytes, cache_control: str = CACHE_CONTROL) -> None:
        """Upload `body`; IMMUTABLE for a key named by its content."""
        obstore.put(
            self._store,
            key,
            body,
            use_multipart=False,
            attributes=attributes(key, cache_control),
        )

    def put_file(
        self, key: str, path: Path, cache_control: str = CACHE_CONTROL
    ) -> None:
        """Upload a file from disk, in parts when large."""
        obstore.put(self._store, key, path, attributes=attributes(key, cache_control))

    def delete(self, keys: set[str]) -> None:
        """Delete `keys`, skipping those already gone: Garage's bulk delete
        gives NoSuchKey for them, where S3 reports success."""
        if not keys:
            return
        try:
            # obstore sends S3 bulk deletes of up to 1000 keys each.
            obstore.delete(self._store, sorted(keys))
            return
        except GenericError as error:
            if not no_such_key(error):
                raise
        # The error names one key and hides any other key's, so each key is
        # deleted alone to find them.
        for key in sorted(keys):
            try:
                obstore.delete(self._store, [key])
            except GenericError as error:
                if not no_such_key(error):
                    raise
                log.info("delete: %s was already gone", key)
