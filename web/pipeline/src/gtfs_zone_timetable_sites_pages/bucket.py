"""The website bucket the pages go to, over the S3 API."""

import mimetypes
import os
from dataclasses import dataclass
from pathlib import PurePosixPath

import obstore
from obstore.store import ObjectStore, S3Store

# Named by content hash: a new build gets new names, so a copy never goes stale.
IMMUTABLE = "public, max-age=31536000, immutable"
# Pages, sitemaps and the like: replaced in place on every change.
SHORT = "public, max-age=600"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".xml": "application/xml",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
    ".webmanifest": "application/manifest+json",
}


def content_type(key: str) -> str:
    suffix = PurePosixPath(key).suffix
    return (
        CONTENT_TYPES.get(suffix)
        or mimetypes.guess_type(key)[0]
        or "application/octet-stream"
    )


@dataclass(frozen=True)
class BucketSettings:
    endpoint: str
    bucket: str
    access_key: str
    secret_key: str
    region: str

    @classmethod
    def from_env(cls) -> "BucketSettings":
        return cls(
            endpoint=os.environ["S3_ENDPOINT"],
            bucket=os.environ.get("S3_BUCKET", "globe.gtfs.zone"),
            access_key=os.environ["S3_ACCESS_KEY"],
            secret_key=os.environ["S3_SECRET_KEY"],
            region=os.environ.get("S3_REGION", "garage"),
        )


def s3_store(settings: BucketSettings) -> ObjectStore:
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


class Bucket:
    """list_keys / get / put / delete against one store, keys under `prefix`."""

    def __init__(self, store: ObjectStore, prefix: str = "") -> None:
        self._store = store
        self._prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""

    def _key(self, key: str) -> str:
        return f"{self._prefix}{key}"

    def list_keys(self, prefix: str) -> set[str]:
        full = self._key(prefix)
        return {
            meta["path"][len(self._prefix) :]
            for batch in obstore.list(self._store, prefix=full)
            for meta in batch
        }

    def get(self, key: str) -> bytes | None:
        try:
            return bytes(obstore.get(self._store, self._key(key)).bytes())
        except FileNotFoundError:
            return None

    def put(self, key: str, body: bytes, cache_control: str = SHORT) -> None:
        obstore.put(
            self._store,
            self._key(key),
            body,
            use_multipart=False,
            attributes={
                "Content-Type": content_type(key),
                "Cache-Control": cache_control,
            },
        )

    def delete(self, keys: set[str]) -> None:
        # obstore sends S3 bulk deletes of up to 1000 keys each.
        if keys:
            obstore.delete(self._store, sorted(self._key(key) for key in keys))
