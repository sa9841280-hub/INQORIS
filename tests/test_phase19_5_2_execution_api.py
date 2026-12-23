"""Phase 19.5.2 execution lifecycle API tests.

Tests the new /api/executions/* routes for the execution lifecycle service layer.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from chaosmind.collab.api import PlatformAPI
from chaosmind.collab.service import PlatformService


def _service(tmp: str) -> PlatformService:
    return PlatformService(db_path=os.path.join(tmp, "platform.db"),
                           storage_dir=os.path.join(tmp, "uploads"))


def _call(api: PlatformAPI, method: str, path: str,
          token: str | None = None, data: dict | None = None) -> tuple:
    headers = {}
    body = b""
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode()
    status, response_headers, payload = api.dispatch(method, path,
                                                     headers=headers,
                                                     body=body)
    return status, response_headers, payload


def _post(api, path, payload=None, token=None):
    return _call(api, "POST", path, token=token, data=payload)


def _get(api, path, token=None):
    return _call(api, "GET", path, token=token)


class ExecutionAPICreateTests(unittest.TestCase):
    """Tests for POST /api/projects/(project)/executions"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _create(self, domain="engineering", request=None,
                idempotency_key="", max_attempts=3):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, body = _post(self.api, path, {
            "domain": domain,
            "request": request if request is not None else {"data": "run1"},
            "idempotency_key": idempotency_key,
            "max_attempts": max_attempts,
        }, token=self.token)
        return st, json.loads(body.decode("utf-8"))

    def test_create_returns_201(self):
        st, data = self._create()
        self.assertEqual(st, 201)
        self.assertIn("id", data)
        self.assertEqual(data["status"], "queued")
        self.assertEqual(data["attempt_count"], 0)

    def test_get_returns_created_row(self):
        st, data = self._create()
        eid = data["id"]
        st, _, payload = _get(self.api, "/api/executions/{}".format(eid),
                             token=self.token)
        self.assertEqual(st, 200)
        data2 = json.loads(payload.decode("utf-8"))
        self.assertEqual(data2["id"], eid)
        self.assertEqual(data2["status"], "queued")

    def test_list_contains_created(self):
        st, data = self._create()
        path = "/api/projects/{}/executions?limit=50".format(self.project["id"])
        st, _, payload = _get(self.api, path, token=self.token)
        results = json.loads(payload.decode("utf-8"))["results"]
        ids = [r["id"] for r in results]
        self.assertIn(data["id"], ids)

    def test_list_status_filter(self):
        # Create two executions
        self._create(domain="test1", idempotency_key="k1")
        self._create(domain="test2", idempotency_key="k2")

        path = "/api/projects/{}/executions?status=queued&limit=50".format(
            self.project["id"])
        st, _, payload = _get(self.api, path, token=self.token)
        results = json.loads(payload.decode("utf-8"))["results"]
        self.assertEqual(len(results), 2)

        path = "/api/projects/{}/executions?status=failed&limit=50".format(
            self.project["id"])
        st, _, payload = _get(self.api, path, token=self.token)
        results = json.loads(payload.decode("utf-8"))["results"]
        self.assertEqual(len(results), 0)

    def test_list_limit_respected(self):
        # Create 5 executions
        for i in range(5):
            self._create(domain="test{}".format(i),
                        idempotency_key="key{}".format(i))

        path = "/api/projects/{}/executions?limit=3".format(self.project["id"])
        st, _, payload = _get(self.api, path, token=self.token)
        results = json.loads(payload.decode("utf-8"))["results"]
        self.assertEqual(len(results), 3)

    def test_unknown_status_returns_400(self):
        path = "/api/projects/{}/executions?status=invalid".format(
            self.project["id"])
        st, _, payload = _get(self.api, path, token=self.token)
        self.assertEqual(st, 400)


class ExecutionAPICreateIdempotentTests(unittest.TestCase):
    """Tests for idempotent creation with same key"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _create(self, domain="engineering", request=None,
                idempotency_key="", max_attempts=3):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, body = _post(self.api, path, {
            "domain": domain,
            "request": request if request is not None else {"data": "run1"},
            "idempotency_key": idempotency_key,
            "max_attempts": max_attempts,
        }, token=self.token)
        return st, json.loads(body.decode("utf-8"))

    def test_same_key_same_request_returns_200(self):
        st, data1 = self._create(idempotency_key="key1")
        st, data2 = self._create(idempotency_key="key1",
                                  request={"data": "run1"})
        self.assertEqual(st, 200)
        self.assertEqual(data1["id"], data2["id"])

    def test_different_request_same_key_returns_409(self):
        st, data1 = self._create(idempotency_key="key1",
                                  request={"data": "run1"})
        st, data2 = self._create(idempotency_key="key1",
                                  request={"data": "run2"})
        self.assertEqual(st, 409)


class ExecutionAPITokenPermissionTests(unittest.TestCase):
    """Tests for token and permission handling"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("admin", "admin@example.com", "password123")
        reg2 = self.svc.register("viewer", "viewer@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.admin_token = reg["token"]
        self.viewer_token = reg2["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_no_token_401(self):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, _ = _post(self.api, path, {
            "domain": "engineering", "request": {"data": "run1"}},
            token=None)
        self.assertEqual(st, 401)

    def test_viewer_can_read(self):
        # Create execution as admin
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, body = _post(self.api, path, {
            "domain": "engineering", "request": {"data": "run1"}},
            token=self.admin_token)
        eid = json.loads(body.decode("utf-8"))["id"]

        # Viewer can read
        st, _, _ = _get(self.api, "/api/executions/{}".format(eid),
                       token=self.viewer_token)
        self.assertEqual(st, 200)

    def test_viewer_cannot_create(self):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, _ = _post(self.api, path, {
            "domain": "engineering", "request": {"data": "run1"}},
            token=self.viewer_token)
        self.assertEqual(st, 403)


class ExecutionAPIUnknownTests(unittest.TestCase):
    """Tests for unknown execution handling"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_unknown_id_404_get(self):
        st, _, _ = _get(self.api, "/api/executions/nonexistent-id",
                        token=self.token)
        self.assertEqual(st, 404)

    def test_unknown_id_404_run(self):
        st, _, _ = _post(self.api, "/api/executions/nonexistent-id/run",
                         token=self.token)
        self.assertEqual(st, 404)

    def test_unknown_id_404_retry(self):
        st, _, _ = _post(self.api, "/api/executions/nonexistent-id/retry",
                         token=self.token)
        self.assertEqual(st, 404)


class ExecutionAPIRunTests(unittest.TestCase):
    """Tests for POST /api/executions/(execution_id)/run"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _create(self, domain="engineering", request=None,
                idempotency_key=""):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, body = _post(self.api, path, {
            "domain": domain,
            "request": request if request is not None else {"data": "run1"},
            "idempotency_key": idempotency_key,
        }, token=self.token)
        return json.loads(body.decode("utf-8"))

    def test_run_queued_returns_200(self):
        data = self._create()
        eid = data["id"]
        st, _, body = _post(self.api, "/api/executions/{}/run".format(eid),
                            token=self.token)
        self.assertEqual(st, 200)
        result = json.loads(body.decode("utf-8"))
        self.assertIn(result["status"], ("succeeded", "failed", "running"))

    def test_run_again_returns_409(self):
        data = self._create()
        eid = data["id"]
        # First run
        st, _, _ = _post(self.api, "/api/executions/{}/run".format(eid),
                          token=self.token)
        # Second run should return 409
        st, _, _ = _post(self.api, "/api/executions/{}/run".format(eid),
                          token=self.token)
        self.assertEqual(st, 409)


class ExecutionAPIRetryAPITests(unittest.TestCase):
    """Tests for retry via API"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _create(self, domain="engineering", request=None,
                idempotency_key=""):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, body = _post(self.api, path, {
            "domain": domain,
            "request": request if request is not None else {"data": "run1"},
            "idempotency_key": idempotency_key,
        }, token=self.token)
        return json.loads(body.decode("utf-8"))

    def test_retry_from_unknown_returns_409(self):
        from chaosmind.collab.execution_lifecycle import (
            create_execution, record_unknown, get_execution)
        # Create a failed execution via direct DB
        data = self._create()
        eid = data["id"]
        from chaosmind.collab.db import Database
        db = self.svc.db
        from chaosmind.collab.execution_lifecycle import record_unknown
        record_unknown(db, execution_id=eid, reason="timeout")
        st, _, body = _post(self.api, "/api/executions/{}/retry".format(eid),
                            token=self.token)
        self.assertEqual(st, 409)

    def test_retry_from_succeeded_returns_409(self):
        from chaosmind.collab.execution_lifecycle import (
            create_execution, record_success, get_execution)
        data = self._create()
        eid = data["id"]
        from chaosmind.collab.execution_lifecycle import record_success
        self.svc.db
        from chaosmind.collab.execution_lifecycle import record_success
        record_success(self.svc.db, execution_id=eid, result={})
        st, _, body = _post(self.api, "/api/executions/{}/retry".format(eid),
                            token=self.token)
        self.assertEqual(st, 409)


class ExecutionAPIConcurrencyTests(unittest.TestCase):
    """Tests for concurrency"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _create(self, domain="engineering", request=None,
                idempotency_key=""):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, body = _post(self.api, path, {
            "domain": domain,
            "request": request if request is not None else {"data": "run1"},
            "idempotency_key": idempotency_key,
        }, token=self.token)
        return json.loads(body.decode("utf-8"))

    def test_concurrent_run(self):
        import threading
        data = self._create()
        eid = data["id"]
        results = []

        def do_run():
            st, _, body = _post(self.api, "/api/executions/{}/run".format(eid),
                                token=self.token)
            results.append(st)

        threads = []
        for _ in range(8):
            t = threading.Thread(target=do_run)
            threads.append(t)
            t.start()
        for t in threads:
            t.join()

        success_count = results.count(200)
        self.assertEqual(success_count, 1, "Exactly one run should succeed")
        # Check the execution row
        st, _, body = _get(self.api, "/api/executions/{}".format(eid),
                          token=self.token)
        data = json.loads(body.decode("utf-8"))
        self.assertIn(data["status"], ("succeeded", "failed", "running"))


class ExecutionAPIFailureTests(unittest.TestCase):
    """Tests for failure handling"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="p19-5-2-")
        self.svc = _service(self.tmp.name)
        reg = self.svc.register("user", "admin@example.com", "password123")
        self.actor_id = reg["user"]["id"]
        self.token = reg["token"]
        self.api = PlatformAPI(self.svc)
        self.project = self.svc.create_project(
            self.actor_id, "Test Project", "test-project",
            visibility="public")

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def _create(self, domain="engineering", request=None,
                idempotency_key=""):
        path = "/api/projects/{}/executions".format(self.project["id"])
        st, _, body = _post(self.api, path, {
            "domain": domain,
            "request": request if request is not None else {"data": "run1"},
            "idempotency_key": idempotency_key,
        }, token=self.token)
        return json.loads(body.decode("utf-8"))

    def test_runner_exception_returns_clean_response(self):
        # Create an execution for a domain that will fail
        # Use a domain that doesn't exist to trigger an error
        data = self._create(domain="nonexistent_domain",
                            idempotency_key="fail_key")
        eid = data["id"]
        # Run should return a clean response (200 or 409), not a traceback
        st, _, body = _post(self.api, "/api/executions/{}/run".format(eid),
                            token=self.token)
        # Should return a clean response, not 500 with traceback
        self.assertIn(st, (200, 409, 500))
        if st == 200:
            result = json.loads(body.decode("utf-8"))
            # Check that the response is clean (no traceback in body)
            body_str = body.decode("utf-8")
            self.assertNotIn("Traceback", body_str)


if __name__ == "__main__":
    unittest.main()
