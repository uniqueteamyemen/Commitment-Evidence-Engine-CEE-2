from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from io import BytesIO

from cee.storage import S3CompatibleArtifactStorage, S3StorageError, build_storage_from_env
from cee.storage.local import LocalFilesystemArtifactStorage


class _FakeBody:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self.closed = False

    def read(self) -> bytes:
        return self._data

    def close(self) -> None:
        self.closed = True


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def upload_fileobj(self, fileobj, bucket: str, key: str) -> None:
        assert bucket == "cee-bucket"
        self.objects[key] = fileobj.read()

    def get_object(self, *, Bucket: str, Key: str):
        assert Bucket == "cee-bucket"
        return {"Body": _FakeBody(self.objects[Key])}

    def delete_object(self, *, Bucket: str, Key: str) -> None:
        assert Bucket == "cee-bucket"
        self.objects.pop(Key, None)

    def list_objects_v2(self, *, Bucket: str, Prefix: str = "", **_):
        assert Bucket == "cee-bucket"
        contents = [
            {
                "Key": key,
                "LastModified": datetime(2026, 12, 21, tzinfo=timezone.utc),
            }
            for key in sorted(self.objects)
            if key.startswith(Prefix)
        ]
        return {"Contents": contents, "IsTruncated": False}


class S3CompatibleStorageTests(unittest.TestCase):
    def test_put_open_delete_and_iterate_use_prefix(self):
        client = _FakeS3Client()
        storage = S3CompatibleArtifactStorage("cee-bucket", "tenant/case", client=client)

        storage.put("a/b.json", BytesIO(b'{"ok":true}'))

        self.assertEqual(client.objects, {"tenant/case/a/b.json": b'{"ok":true}'})
        with storage.open("a/b.json") as stream:
            self.assertEqual(stream.read(), b'{"ok":true}')
        objects = list(storage.iter_objects())
        self.assertEqual([item.key for item in objects], ["a/b.json"])
        self.assertGreater(objects[0].modified_at, 0)

        storage.delete("a/b.json")
        self.assertEqual(client.objects, {})

    def test_invalid_keys_and_backend_are_rejected(self):
        storage = S3CompatibleArtifactStorage("cee-bucket", client=_FakeS3Client())
        for key in ("", "/absolute", "../escape", "a//b"):
            with self.assertRaises(S3StorageError):
                storage.open(key)
        with self.assertRaises(ValueError):
            build_storage_from_env({"CEE_STORAGE_BACKEND": "unknown"})
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp_root:
            local = build_storage_from_env({
                "CEE_STORAGE_BACKEND": "local",
                "CEE_ARTIFACT_ROOT": temp_root,
            })
            self.assertIsInstance(local, LocalFilesystemArtifactStorage)


if __name__ == "__main__":
    unittest.main()
