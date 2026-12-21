from __future__ import annotations

import os
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from cee.api import create_app
from cee.identity import AuthService
from cee.storage import LocalFilesystemArtifactStorage


DATABASE_URL = os.environ.get("CEE_DATABASE_URL")
PASSWORD = "correct-horse-battery-2026"


@unittest.skipUnless(DATABASE_URL, "CEE_DATABASE_URL is required for identity integration tests")
class IdentityAndActivityApiTests(unittest.TestCase):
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
        self.auth = AuthService(self.session_factory)
        self.auth.ensure_tenant(self.tenant_id, "Identity integration tenant")
        self.username = f"owner-{uuid4().hex[:10]}"
        self.user = self.auth.create_user(
            username=self.username,
            password=PASSWORD,
            display_name="Integration Owner",
        )
        self.auth.grant_membership(
            user_id=self.user["user_id"],
            tenant_id=self.tenant_id,
            role="owner",
        )
        self.temp_root = tempfile.TemporaryDirectory(prefix="cee-identity-")
        self.storage = LocalFilesystemArtifactStorage(self.temp_root.name)
        self.app = create_app(
            session_factory=self.session_factory,
            storage=self.storage,
            identity_service=self.auth,
            software_commit_sha="0123456789abcdef0123456789abcdef01234567",
        )
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.temp_root.cleanup()

    def login(self, username: str) -> str:
        response = self.client.post("/auth/login", json={
            "username": username,
            "password": PASSWORD,
            "tenant_id": self.tenant_id,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["session_token"]

    @staticmethod
    def headers(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def create_case(self, token: str) -> dict:
        response = self.client.post(
            "/cases",
            headers=self.headers(token),
            json={
                "title": "Authenticated case",
                "profile_id": "commitment.quantity_threshold",
                "profile_version": "0.1",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_session_auth_activity_log_metrics_and_logout(self):
        self.assertEqual(self.client.get("/cases").status_code, 401)

        token = self.login(self.username)
        me = self.client.get("/auth/me", headers=self.headers(token))
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["user_id"], self.user["user_id"])
        self.assertEqual(me.json()["tenant_id"], self.tenant_id)
        self.assertEqual(me.json()["role"], "owner")

        created = self.client.post(
            "/cases",
            headers=self.headers(token),
            json={
                "title": "Authenticated case",
                "profile_id": "commitment.quantity_threshold",
                "profile_version": "0.1",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        reference = created.headers.get("x-cee-request-id")
        self.assertTrue(reference)
        self.assertEqual(self.client.get("/cases").status_code, 401)

        activity = self.client.get("/activity?limit=25", headers=self.headers(token))
        self.assertEqual(activity.status_code, 200, activity.text)
        events = activity.json()["results"]
        matching = [item for item in events if item["operation"] == "POST /cases"]
        self.assertTrue(matching, events)
        event = matching[0]
        self.assertEqual(event["actor_id"], self.user["user_id"])
        self.assertEqual(event["tenant_id"], self.tenant_id)
        self.assertEqual(event["status_code"], 201)
        self.assertEqual(event["reference"], reference)
        self.assertTrue(event["target_type"])
        self.assertTrue(event["target_id"])
        self.assertTrue(event["occurred_at"])

        metrics = self.client.get("/metrics")
        self.assertEqual(metrics.status_code, 200, metrics.text)
        self.assertIn("cee_http_requests_total", metrics.text)
        self.assertIn('method="POST"', metrics.text)
        self.assertIn('status="201"', metrics.text)

        logout = self.client.post("/auth/logout", headers=self.headers(token))
        self.assertEqual(logout.status_code, 200, logout.text)
        self.assertTrue(logout.json()["revoked"])
        self.assertEqual(
            self.client.get("/auth/me", headers=self.headers(token)).status_code,
            401,
        )

    def test_viewer_role_is_read_only_and_reviewer_id_is_not_accepted_from_client(self):
        owner_token = self.login(self.username)
        self.create_case(owner_token)

        viewer_name = f"viewer-{uuid4().hex[:10]}"
        viewer = self.auth.create_user(username=viewer_name, password=PASSWORD)
        self.auth.grant_membership(
            user_id=viewer["user_id"],
            tenant_id=self.tenant_id,
            role="viewer",
        )
        viewer_token = self.login(viewer_name)

        self.assertEqual(
            self.client.get("/cases", headers=self.headers(viewer_token)).status_code,
            200,
        )
        denied = self.client.post(
            "/cases",
            headers=self.headers(viewer_token),
            json={
                "title": "Viewer must not create",
                "profile_id": "commitment.quantity_threshold",
                "profile_version": "0.1",
            },
        )
        self.assertEqual(denied.status_code, 403, denied.text)

        owner_created = self.create_case(owner_token)
        impersonated = self.client.post(
            f"/cases/{owner_created['case_id']}/evidence/evidence-unknown/review",
            headers=self.headers(owner_token),
            json={
                "action": "accept",
                "reason": "attempted identity injection",
                "reviewer_id": "forged-reviewer",
            },
        )
        self.assertEqual(impersonated.status_code, 422, impersonated.text)

        bad_login = self.client.post("/auth/login", json={
            "username": self.username,
            "password": "wrong-password-000",
            "tenant_id": self.tenant_id,
        })
        self.assertEqual(bad_login.status_code, 401, bad_login.text)


if __name__ == "__main__":
    unittest.main()
