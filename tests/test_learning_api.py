import os
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import api_server
from core.learning import LearningStore


class LearningApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store = LearningStore(os.path.join(self.temp_dir.name, "candidates.json"))
        self.original_learning = getattr(api_server.agent, "learning", None)
        api_server.agent.learning = self.store
        self.addCleanup(setattr, api_server.agent, "learning", self.original_learning)
        self.client = TestClient(api_server.app)
        self.auth = mock.patch.multiple(
            api_server,
            ACCESS_TOKEN="read-token",
            ADMIN_TOKEN="admin-token",
        )
        self.auth.start()
        self.addCleanup(self.auth.stop)

    def _create(self, suffix=""):
        candidate, _ = self.store.create_candidate(
            kind="memory",
            title=f"Preference{suffix}",
            content=f"Use concise responses{suffix}",
            reason="Stable user preference",
        )
        return candidate

    def test_listing_requires_read_access_and_filters_status(self):
        pending = self._create(" pending")
        approved = self._create(" approved")
        self.store.review_candidate(approved.id, "approve")

        forbidden = self.client.get("/learning-candidates?status=pending")
        response = self.client.get(
            "/learning-candidates?status=pending",
            headers={"X-Access-Token": "read-token"},
        )

        self.assertEqual(403, forbidden.status_code)
        self.assertEqual(200, response.status_code)
        body = response.json()
        self.assertEqual([pending.id], [item["id"] for item in body["candidates"]])
        self.assertEqual("pending", body["status"])
        self.assertIn("visual_learning_enabled", body)

    def test_listing_returns_bounded_visual_skill_metadata_compatibly(self):
        feedback = self.store.create_visual_feedback(
            session_id="session-1",
            cycle=1,
            target_scope="极简扫雷",
            verdict="incorrect",
            label="重复点击",
            correction="优先选择深色凸起的未翻开格。",
            scene_summary="棋盘可见",
            actions=[
                {
                    "type": "click",
                    "x": 0.5,
                    "y": 0.5,
                    "button": "left",
                    "clicks": 1,
                }
            ],
            expected_change="格子打开",
            outcome="没有变化",
            success=False,
            error_type="effect_not_observed",
        )
        visual, _ = self.store.create_visual_skill_candidate(
            title="扫雷格子识别",
            target_scope="极简扫雷",
            task_cues=["扫雷", "未翻开格子"],
            rules=["优先选择深色凸起的格子。"],
            feedback_ids=[feedback.id],
            reason="用户纠正了格子状态判断。",
        )
        general = self._create(" general")

        response = self.client.get(
            "/learning-candidates?status=pending",
            headers={"X-Access-Token": "read-token"},
        )

        self.assertEqual(200, response.status_code)
        by_id = {item["id"]: item for item in response.json()["candidates"]}
        self.assertEqual("visual", by_id[visual.id]["skill_type"])
        self.assertEqual("极简扫雷", by_id[visual.id]["metadata"]["target_scope"])
        self.assertEqual([feedback.id], by_id[visual.id]["metadata"]["feedback_ids"])
        self.assertNotIn("correction", str(by_id[visual.id]))
        self.assertEqual("general", by_id[general.id]["skill_type"])
        self.assertEqual({}, by_id[general.id]["metadata"])

    def test_review_requires_admin_not_read_token(self):
        candidate = self._create()
        path = f"/learning-candidates/{candidate.id}/review"

        read_only = self.client.post(
            path,
            headers={"X-Access-Token": "read-token"},
            json={"decision": "approve"},
        )
        admin = self.client.post(
            path,
            headers={"X-Admin-Token": "admin-token"},
            json={"decision": "approve", "note": "Confirmed"},
        )

        self.assertEqual(403, read_only.status_code)
        self.assertEqual(200, admin.status_code)
        body = admin.json()
        self.assertTrue(body["changed"])
        self.assertEqual("approved", body["candidate"]["status"])
        self.assertEqual("Confirmed", body["candidate"]["review_note"])

    def test_review_is_idempotent_and_conflicting_decision_is_409(self):
        candidate = self._create()
        path = f"/learning-candidates/{candidate.id}/review"
        headers = {"X-Admin-Token": "admin-token"}

        first = self.client.post(path, headers=headers, json={"decision": "reject"})
        same = self.client.post(path, headers=headers, json={"decision": "reject"})
        conflict = self.client.post(path, headers=headers, json={"decision": "approve"})

        self.assertEqual(200, first.status_code)
        self.assertTrue(first.json()["changed"])
        self.assertEqual(200, same.status_code)
        self.assertFalse(same.json()["changed"])
        self.assertEqual(409, conflict.status_code)
        self.assertEqual("review_conflict", conflict.json()["detail"]["error_type"])

    def test_validation_and_not_found_errors_do_not_leak_candidate_content(self):
        candidate = self._create()
        headers = {"X-Admin-Token": "admin-token"}

        invalid = self.client.post(
            f"/learning-candidates/{candidate.id}/review",
            headers=headers,
            json={"decision": "enable"},
        )
        missing = self.client.post(
            "/learning-candidates/lc_missing/review",
            headers=headers,
            json={"decision": "approve"},
        )

        self.assertEqual(422, invalid.status_code)
        self.assertEqual(404, missing.status_code)
        self.assertEqual("not_found", missing.json()["detail"]["error_type"])
        self.assertNotIn(candidate.content, str(missing.json()))

    def test_review_trace_is_sanitized(self):
        candidate = self._create()
        response = self.client.post(
            f"/learning-candidates/{candidate.id}/review",
            headers={"X-Admin-Token": "admin-token"},
            json={"decision": "approve"},
        )

        trace = response.json()["trace_event"]
        self.assertEqual("learning_candidate_reviewed", trace["event"])
        self.assertEqual(candidate.id, trace["candidate_id"])
        self.assertEqual("approved", trace["status"])
        self.assertNotIn("content", trace)
        self.assertNotIn("title", trace)
        self.assertNotIn("reason", trace)

    def test_invalid_status_returns_structured_400(self):
        response = self.client.get(
            "/learning-candidates?status=active",
            headers={"X-Access-Token": "read-token"},
        )

        self.assertEqual(400, response.status_code)
        self.assertEqual("invalid_argument", response.json()["detail"]["error_type"])


if __name__ == "__main__":
    unittest.main()
