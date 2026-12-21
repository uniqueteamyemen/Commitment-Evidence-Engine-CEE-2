"""Provider-neutral storage adapters for CEE artifacts."""

from .base import ArtifactStorage, StoredObject
from .factory import build_storage_from_env
from .local import LocalFilesystemArtifactStorage, StoragePathError
from .s3 import S3CompatibleArtifactStorage, S3StorageError

__all__ = [
    "ArtifactStorage",
    "StoredObject",
    "LocalFilesystemArtifactStorage",
    "StoragePathError",
    "S3CompatibleArtifactStorage",
    "S3StorageError",
    "build_storage_from_env",
]
