from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from cee.api import RequestContext, create_app
from cee.backup import BackupError, TenantBackupService
from cee.persistence.models import TenantRow
from cee.storage import LocalFilesystemArtifactStorage


DATABASE_URL = os.environ.get("CEE_DATABASE_URL")


@unittest.skipUnless(DATABASE_URL, "CEE_DATABASE_URL is required for backup integration tests")
class TenantBackupRestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cee.persistence.database import build_engine, build_session_factory

        cls.engine = build_engine(DATABASE_URL)
        cls.session_factory = build_session_factory(cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        self.tenant_id = f"tenant-{uuid4().hex}"
        self.actor_id = f"backup-actor-{uuid4().hex[:10]}"
        with self.session_factory() as session, session.begin():
            session.add(TenantRow(
                tenant_id=self.tenant_id,
                name="Backup integration tenant",
                created_at=datetime.now(timezone.utc),
            ))
        self.storage_root = tempfile.TemporaryDirectory(prefix="cee-backup-store-")
        self.storage = LocalFilesystemArtifactStorage(self.storage_root.name)
        self.backup_root = tempfile.TemporaryDirectory(prefix="cee-backup-dir-")
        self.backup_dir = Path(self.backup_root.name) / "snapshot-1"
        self.app = create_app(
            session_factory=self.session_factory,
            storage=self.storage,
            context_provider=lambda: RequestContext(
                tenant_id=self.tenant_id,
                actor_id=self.actor_id,
            ),
            software_commit_sha="0123456789abcdef0123456789abcdef01234567",
        )
        self.client = TestClient(self.app)
        self.service = TenantBackupService(
            session_factory=self.session_factory,
            storage=self.storage,
        )

    def tearDown(self):
        self.client.close()
        self.storage_root.cleanup()
        self.backup_root.cleanup()

    def test_tenant_backup_restores_database_rows_and_artifact_bytes(self):
        created = self.client.post("/cases", json={
            "title": "Backup recovery case",
            "profile_id": "commitment.quantity_threshold",
            "profile_version": "0.1",
        })
        self.assertEqual(created.status_code, 201, created.text)
        case_id = created.json()["case_id"]
        content = b"backup-restore content with exact bytes\n"
        uploaded = self.client.post(
            f"/cases/{case_id}/inputs",
            files={"file": ("evidence.txt", content, "text/plain")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        upload = uploaded.json()
        artifact_id = upload["artifact_id"]

        summary = self.service.create_backup(
            tenant_id=self.tenant_id,
            destination=self.backup_dir,
        )
        self.assertGreaterEqual(summary["table_counts"]["cases"], 1)
        self.assertEqual(summary["table_counts"]["artifacts"], 1)
        self.assertEqual(summary["artifact_count"], 1)
        manifest = json.loads((self.backup_dir / "manifest.json").read_text(encoding="utf-8"))
        artifact = manifest["artifacts"][0]
        storage_key = artifact["storage_key"]
        self.assertTrue((self.backup_dir / artifact["object_file"]).is_file())

        # Simulate loss of the stored object and restore the whole tenant state.
        self.storage.delete(storage_key)
        with self.assertRaises(FileNotFoundError):
            self.storage.open(storage_key)

        restored = self.service.restore_backup(
            source=self.backup_dir,
            replace_existing=True,
        )
        self.assertEqual(restored["tenant_id"], self.tenant_id)
        self.assertEqual(restored["artifact_count"], 1)
        self.assertEqual(restored["table_counts"]["cases"], summary["table_counts"]["cases"])

        cases = self.client.get("/cases")
        self.assertEqual(cases.status_code, 200, cases.text)
        self.assertIn(case_id, {item["case_id"] for item in cases.json()})
        downloaded = self.client.get(
            f"/cases/{case_id}/artifacts/{artifact_id}/content"
        )
        self.assertEqual(downloaded.status_code, 200, downloaded.text)
        self.assertEqual(downloaded.content, content)

    def test_tampered_backup_manifest_is_rejected(self):
        created = self.client.post("/cases", json={
            "title": "Tamper detection",
            "profile_id": "commitment.quantity_threshold",
            "profile_version": "0.1",
        })
        self.assertEqual(created.status_code, 201, created.text)
        self.service.create_backup(
            tenant_id=self.tenant_id,
            destination=self.backup_dir,
        )
        tampered_dir = Path(self.backup_root.name) / "tampered"
        shutil.copytree(self.backup_dir, tampered_dir)
        manifest_path = tampered_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["table_counts"]["cases"] = 999
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        with self.assertRaises(BackupError):
            self.service.restore_backup(source=tampered_dir, replace_existing=True)


if __name__ == "__main__":
    unittest.main()
