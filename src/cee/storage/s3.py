"""S3-compatible remote artifact storage adapter."""

from __future__ import annotations

import io
from typing import Any, BinaryIO, Iterator

from .base import StoredObject


class S3StorageError(ValueError):
    """Raised for invalid remote storage configuration or keys."""


class S3CompatibleArtifactStorage:
    """Store artifact bytes in an S3-compatible bucket.

    ``client`` may be injected for contract tests; otherwise boto3 is imported
    lazily so the core package keeps zero mandatory runtime dependencies.
    """

    def __init__(
        self,
        bucket: str,
        prefix: str = "",
        *,
        client: Any | None = None,
        endpoint_url: str | None = None,
        region_name: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
    ) -> None:
        if not isinstance(bucket, str) or not bucket.strip():
            raise S3StorageError("bucket must be a non-empty string")
        if not isinstance(prefix, str):
            raise S3StorageError("prefix must be a string")
        self.bucket = bucket.strip()
        self.prefix = prefix.strip("/")
        if client is None:
            try:
                import boto3  # type: ignore[import-not-found]
            except ImportError as exc:  # pragma: no cover - depends on optional extra
                raise RuntimeError(
                    "boto3 is required for CEE_STORAGE_BACKEND=s3; install the remote extra"
                ) from exc
            client = boto3.client(
                "s3",
                endpoint_url=endpoint_url or None,
                region_name=region_name or None,
                aws_access_key_id=access_key_id or None,
                aws_secret_access_key=secret_access_key or None,
            )
        self._client = client

    def _full_key(self, key: str) -> str:
        if not isinstance(key, str) or not key.strip():
            raise S3StorageError("storage key must be a non-empty string")
        if key.startswith("/") or key.startswith("\\"):
            raise S3StorageError("storage key must be relative")
        parts = key.replace("\\", "/").split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise S3StorageError("storage key cannot contain empty, dot, or parent segments")
        return f"{self.prefix}/{key}" if self.prefix else key

    def put(self, key: str, source: BinaryIO) -> None:
        self._client.upload_fileobj(source, self.bucket, self._full_key(key))

    def open(self, key: str) -> BinaryIO:
        response = self._client.get_object(Bucket=self.bucket, Key=self._full_key(key))
        body = response["Body"]
        try:
            data = body.read()
        finally:
            close = getattr(body, "close", None)
            if close is not None:
                close()
        return io.BytesIO(data)

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self.bucket, Key=self._full_key(key))

    def iter_objects(self) -> Iterator[StoredObject]:
        request: dict[str, Any] = {"Bucket": self.bucket}
        if self.prefix:
            request["Prefix"] = self.prefix + "/"
        while True:
            response = self._client.list_objects_v2(**request)
            for item in response.get("Contents", []) or []:
                full_key = item.get("Key", "")
                if not full_key:
                    continue
                relative = (
                    full_key[len(self.prefix) + 1:]
                    if self.prefix
                    else full_key
                )
                if not relative:
                    continue
                modified = item.get("LastModified")
                modified_at = (
                    modified.timestamp()
                    if hasattr(modified, "timestamp")
                    else 0.0
                )
                yield StoredObject(key=relative, modified_at=modified_at)
            if not response.get("IsTruncated"):
                break
            token = response.get("NextContinuationToken")
            if not token:
                break
            request["ContinuationToken"] = token
