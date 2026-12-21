"""Choose the artifact storage backend from explicit environment settings."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from .base import ArtifactStorage
from .local import LocalFilesystemArtifactStorage
from .s3 import S3CompatibleArtifactStorage


def build_storage_from_env(
    environ: Mapping[str, str] | None = None,
) -> ArtifactStorage:
    env = os.environ if environ is None else environ
    backend = env.get("CEE_STORAGE_BACKEND", "local").strip().lower()
    if backend in {"local", "filesystem"}:
        return LocalFilesystemArtifactStorage(
            Path(env.get("CEE_ARTIFACT_ROOT", ".cee-data/artifacts"))
        )
    if backend in {"s3", "s3-compatible"}:
        bucket = env.get("CEE_S3_BUCKET", "").strip()
        if not bucket:
            raise ValueError("CEE_S3_BUCKET is required when CEE_STORAGE_BACKEND=s3")
        return S3CompatibleArtifactStorage(
            bucket=bucket,
            prefix=env.get("CEE_S3_PREFIX", ""),
            endpoint_url=env.get("CEE_S3_ENDPOINT_URL", "") or None,
            region_name=env.get("CEE_S3_REGION", "") or None,
            access_key_id=env.get("CEE_S3_ACCESS_KEY_ID", "") or None,
            secret_access_key=env.get("CEE_S3_SECRET_ACCESS_KEY", "") or None,
        )
    raise ValueError(
        "CEE_STORAGE_BACKEND must be 'local' or 's3'"
    )
