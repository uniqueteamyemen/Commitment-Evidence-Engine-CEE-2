"""Logical tenant backup and restore with SHA-256-verified artifact blobs."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, text

from ..persistence.models import Base, UTCDateTime
from ..schema import format_timestamp, sha256_hex

BACKUP_FORMAT = "cee.tenant-backup/1.0"
_ARTIFACT_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")

# Case-platform data. Identity/session/activity records are deliberately not
# mixed into this transferable tenant-data backup; they belong to deployment
# administration and are not restored by this service.
_BACKUP_TABLE_NAMES = (
    "tenants",
    "cases",
    "case_inputs",
    "pipeline_jobs",
    "artifacts",
    "input_artifacts",
    "source_observations",
    "evidence_records",
    "evidence_normalizations",
    "review_events",
    "run_manifests",
    "assessment_results",
    "matching_contract_versions",
    "matching_runs",
)


class BackupError(RuntimeError):
    """A backup cannot be created or restored safely."""


def _ordered_tables():
    known = [
        table for table in Base.metadata.sorted_tables
        if table.name in _BACKUP_TABLE_NAMES
    ]
    if {table.name for table in known} != set(_BACKUP_TABLE_NAMES):
        raise BackupError("backup table metadata is incomplete")
    return known


def _encode_row(row: Any, table: Any) -> dict[str, Any]:
    encoded: dict[str, Any] = {}
    for key in row.keys():
        value = row[key]
        if isinstance(value, datetime):
            encoded[key] = value.astimezone(timezone.utc).isoformat()
        else:
            encoded[key] = value
    return encoded


def _decode_row(row: dict[str, Any], table: Any) -> dict[str, Any]:
    if set(row) - set(table.c.keys()):
        raise BackupError(f"backup row for {table.name} has unknown columns")
    decoded: dict[str, Any] = {}
    for key, value in row.items():
        column = table.c[key]
        if value is not None and isinstance(column.type, UTCDateTime) and isinstance(value, str):
            decoded[key] = datetime.fromisoformat(value)
        else:
            decoded[key] = value
    return decoded


class TenantBackupService:
    """Create and restore one tenant's case data and artifact bytes."""

    def __init__(self, *, session_factory: Any, storage: Any) -> None:
        self._session_factory = session_factory
        self._storage = storage

    def create_backup(self, *, tenant_id: str, destination: str | Path) -> dict[str, Any]:
        destination_path = Path(destination).resolve()
        if destination_path.exists() and any(destination_path.iterdir()):
            raise BackupError("backup destination must be absent or empty")
        destination_path.mkdir(parents=True, exist_ok=True)
        objects_dir = destination_path / "objects"
        objects_dir.mkdir(parents=True, exist_ok=True)

        tables = _ordered_tables()
        table_data: dict[str, list[dict[str, Any]]] = {}
        with self._session_factory() as session:
            for table in tables:
                rows = session.execute(
                    select(table).where(table.c.tenant_id == tenant_id)
                ).mappings().all()
                table_data[table.name] = [
                    _encode_row(row, table) for row in rows
                ]
        if not table_data["tenants"]:
            raise BackupError("tenant not found")

        artifact_files: list[dict[str, Any]] = []
        for artifact in table_data["artifacts"]:
            artifact_id = artifact.get("artifact_id")
            storage_key = artifact.get("storage_key")
            sha256 = artifact.get("artifact_sha256")
            if (
                not isinstance(artifact_id, str)
                or _ARTIFACT_ID_PATTERN.fullmatch(artifact_id) is None
                or not isinstance(storage_key, str)
                or not isinstance(sha256, str)
            ):
                raise BackupError("artifact metadata is invalid")
            with self._storage.open(storage_key) as stream:
                data = stream.read()
            actual_sha256 = hashlib.sha256(data).hexdigest()
            if actual_sha256 != sha256:
                raise BackupError(f"artifact {artifact_id} failed SHA-256 verification")
            object_name = f"{artifact_id}.bin"
            (objects_dir / object_name).write_bytes(data)
            artifact_files.append({
                "artifact_id": artifact_id,
                "storage_key": storage_key,
                "artifact_sha256": sha256,
                "byte_length": len(data),
                "object_file": f"objects/{object_name}",
            })

        manifest: dict[str, Any] = {
            "format": BACKUP_FORMAT,
            "tenant_id": tenant_id,
            "created_at": format_timestamp(datetime.now(timezone.utc)),
            "tables": table_data,
            "table_counts": {
                name: len(rows) for name, rows in table_data.items()
            },
            "artifacts": artifact_files,
        }
        manifest["manifest_sha256"] = sha256_hex(manifest)
        (destination_path / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2),
            encoding="utf-8",
        )
        return {
            "format": BACKUP_FORMAT,
            "tenant_id": tenant_id,
            "destination": str(destination_path),
            "table_counts": manifest["table_counts"],
            "artifact_count": len(artifact_files),
            "manifest_sha256": manifest["manifest_sha256"],
        }

    def restore_backup(
        self,
        *,
        source: str | Path,
        tenant_id: str | None = None,
        replace_existing: bool = False,
    ) -> dict[str, Any]:
        source_path = Path(source).resolve()
        manifest_path = source_path / "manifest.json"
        if not manifest_path.is_file():
            raise BackupError("backup manifest is missing")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BackupError("backup manifest is not valid JSON") from exc
        if not isinstance(manifest, dict) or manifest.get("format") != BACKUP_FORMAT:
            raise BackupError("unsupported backup format")
        expected_manifest_sha = manifest.get("manifest_sha256")
        manifest_body = {
            key: value for key, value in manifest.items() if key != "manifest_sha256"
        }
        if sha256_hex(manifest_body) != expected_manifest_sha:
            raise BackupError("backup manifest digest does not match")
        target_tenant_id = tenant_id or manifest.get("tenant_id")
        if not isinstance(target_tenant_id, str) or target_tenant_id != manifest.get("tenant_id"):
            raise BackupError("this backup can only be restored to its recorded tenant_id")
        tables = _ordered_tables()
        data_tables = [table for table in tables if table.name != "tenants"]
        table_data = manifest.get("tables")
        if not isinstance(table_data, dict):
            raise BackupError("backup tables are missing")
        for table in tables:
            if table.name not in table_data or not isinstance(table_data[table.name], list):
                raise BackupError(f"backup table {table.name} is missing")

        with self._session_factory() as session, session.begin():
            tenants_table = Base.metadata.tables["tenants"]
            tenant_exists = session.execute(
                select(tenants_table.c.tenant_id).where(
                    tenants_table.c.tenant_id == target_tenant_id
                )
            ).scalar_one_or_none() is not None
            if tenant_exists and not replace_existing:
                raise BackupError("tenant already exists; use replace_existing to restore over it")
            is_mysql = session.get_bind().dialect.name == "mysql"
            if is_mysql:
                # The manifest is a validated snapshot of the same schema. Temporarily
                # disable FK checks so self-referencing matching contract revisions and
                # dependency order cannot make a valid snapshot unrestorable.
                session.execute(text("SET FOREIGN_KEY_CHECKS=0"))
            try:
                if tenant_exists and replace_existing:
                    for table in reversed(data_tables):
                        session.execute(
                            delete(table).where(table.c.tenant_id == target_tenant_id)
                        )
                for table in tables:
                    rows = [
                        _decode_row(row, table)
                        for row in table_data[table.name]
                    ]
                    if table.name == "tenants":
                        if tenant_exists:
                            continue
                    if rows:
                        session.execute(table.insert(), rows)

                artifacts = manifest.get("artifacts")
                if not isinstance(artifacts, list):
                    raise BackupError("backup artifact index is missing")
                for artifact in artifacts:
                    if not isinstance(artifact, dict):
                        raise BackupError("backup artifact entry is invalid")
                    artifact_id = artifact.get("artifact_id")
                    object_file = artifact.get("object_file")
                    storage_key = artifact.get("storage_key")
                    sha256 = artifact.get("artifact_sha256")
                    if (
                        not isinstance(artifact_id, str)
                        or not isinstance(object_file, str)
                        or not isinstance(storage_key, str)
                        or not isinstance(sha256, str)
                    ):
                        raise BackupError("backup artifact entry is invalid")
                    object_path = (source_path / object_file).resolve()
                    if source_path not in object_path.parents or not object_path.is_file():
                        raise BackupError("backup object file is missing")
                    data = object_path.read_bytes()
                    if hashlib.sha256(data).hexdigest() != sha256:
                        raise BackupError(f"artifact {artifact_id} failed SHA-256 verification")
                    from io import BytesIO
                    self._storage.put(storage_key, BytesIO(data))
            finally:
                if is_mysql:
                    session.execute(text("SET FOREIGN_KEY_CHECKS=1"))

        return {
            "format": BACKUP_FORMAT,
            "tenant_id": target_tenant_id,
            "table_counts": {
                table.name: len(table_data[table.name]) for table in tables
            },
            "artifact_count": len(manifest.get("artifacts", [])),
            "manifest_sha256": expected_manifest_sha,
            "replace_existing": replace_existing,
        }
