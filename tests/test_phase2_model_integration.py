"""Phase 2: real model integration, validation, fallback and language tests."""

import ast
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from chaosmind.models import (
    LocalModelAdapter,
    MockModelAdapter,
    ModelCapability,
    ModelError,
    ModelMessage,
    ModelRequest,
    discover_models,
    validate_structured_output,
)
from chaosmind.models.base import ModelAdapter, ModelResponse
from chaosmind.models.assist import ModelAssistant
from chaosmind.unified.runner import run_domain
from chaosmind.unified.collaboration import run_calibrated_setpoint_workflow
from chaosmind.domains.software_debugging.languages import (
    analyze_source_text, registered_languages,
)
from chaosmind.domains.software_debugging.generic import GenericDebuggingDomain


def _response(text="ok", model="test-model"):
    return {
        "model": model,
        "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 2, "completion_tokens": 2, "total_tokens": 4},
    }


class _ModelHTTPServer:
    """Small local HTTP server that returns scripted model responses."""

    def __init__(self):
        self.mode = "ok"
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return None

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except Exception:
                    payload = None
                outer.requests.append({"path": self.path, "payload": payload})
                try:
                    if outer.mode == "timeout":
                        time.sleep(0.6)
                        outer._send_json(self, 200, _response("late"))
                    elif outer.mode == "malformed":
                        outer._send_bytes(self, 200, b"{not valid json")
                    elif outer.mode == "missing_content":
                        outer._send_json(self, 200, {"model": "m", "choices": []})
                    elif outer.mode == "404":
                        outer._send_bytes(self, 404, b'{"error":"model not found"}')
                    elif outer.mode == "500":
                        outer._send_bytes(self, 500, b'{"error":"temporary failure"}')
                    else:
                        outer._send_json(self, 200, _response('{"status":"ok"}'))
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:%d/v1" % self.httpd.server_address[1]

    @staticmethod
    def _send_json(handler, code, data):
        body = json.dumps(data).encode("utf-8")
        _ModelHTTPServer._send_bytes(handler, code, body, "application/json")

    @staticmethod
    def _send_bytes(handler, code, body, content_type="text/plain"):
        try:
            handler.send_response(code)
            handler.send_header("Content-Type", content_type)
            handler.send_header("Content-Length", str(len(body)))
            handler.end_headers()
            handler.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


class TestLocalAdapterHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = _ModelHTTPServer()

    @classmethod
    def tearDownClass(cls):
        cls.server.close()

    def setUp(self):
        self.server.mode = "ok"
        self.server.requests.clear()

    def _adapter(self, **kwargs):
        defaults = dict(base_url=self.server.url, model="test-model",
                        timeout=2.0, max_attempts=2, retry_delay=0.0)
        defaults.update(kwargs)
        return LocalModelAdapter(**defaults)

    def test_real_http_success_and_structured_payload(self):
        adapter = self._adapter()
        request = ModelRequest(
            messages=[ModelMessage("user", "ping")],
            response_format="json",
        )
        response = adapter.complete(request)
        self.assertEqual(response.text, '{"status":"ok"}')
        self.assertEqual(response.provider, "local")
        self.assertEqual(response.model, "test-model")
        payload = self.server.requests[0]["payload"]
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertEqual(len(self.server.requests), 1)

    def test_server_root_url_normalized(self):
        adapter = LocalModelAdapter(base_url=self.server.url[:-3],
                                    model="test-model", timeout=2.0,
                                    max_attempts=1, retry_delay=0.0)
        response = adapter.complete(ModelRequest(
            messages=[ModelMessage("user", "ping")]))
        self.assertEqual(response.text, '{"status":"ok"}')
        self.assertEqual(self.server.requests[-1]["path"], "/v1/chat/completions")

    def test_malformed_json_http_body_is_invalid_response(self):
        self.server.mode = "malformed"
        adapter = self._adapter()
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(ctx.exception.category, "invalid_response")
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(len(self.server.requests), 1)

    def test_missing_choices_is_invalid_response(self):
        self.server.mode = "missing_content"
        adapter = self._adapter()
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(ctx.exception.category, "invalid_response")
        self.assertEqual(len(self.server.requests), 1)

    def test_model_not_found_404_is_not_retried(self):
        self.server.mode = "404"
        adapter = self._adapter(max_attempts=3)
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(ctx.exception.category, "unavailable")
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(len(self.server.requests), 1)

    def test_http_500_retry_exhaustion_is_bounded(self):
        self.server.mode = "500"
        adapter = self._adapter(max_attempts=2)
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(ctx.exception.category, "unavailable")
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(len(self.server.requests), 2)

    def test_timeout_is_classified_and_bounded(self):
        self.server.mode = "timeout"
        adapter = self._adapter(timeout=0.15, max_attempts=2)
        t0 = time.perf_counter()
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        elapsed = time.perf_counter() - t0
        self.assertEqual(ctx.exception.category, "timeout")
        self.assertEqual(len(self.server.requests), 2)
        self.assertLess(elapsed, 3.0)

    def test_connection_failure_is_unavailable(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        adapter = LocalModelAdapter(
            base_url="http://127.0.0.1:%d/v1" % port, model="x",
            timeout=2.0, max_attempts=1, retry_delay=0.0)
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        # On Windows a closed loopback port can time out instead of refusing.
        self.assertIn(ctx.exception.category, ("unavailable", "timeout"))

    def test_injected_transport_timeout_exception(self):
        def transport(url, payload, timeout):
            raise TimeoutError("simulated timeout")

        adapter = LocalModelAdapter(base_url="http://127.0.0.1:9/v1", model="x",
                                    max_attempts=3, retry_delay=0.0,
                                    transport=transport)
        with self.assertRaises(ModelError) as ctx:
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(ctx.exception.category, "timeout")
        self.assertTrue(ctx.exception.retryable)

    def test_retry_exhaustion_with_injected_transport(self):
        calls = {"n": 0}

        def transport(url, payload, timeout):
            calls["n"] += 1
            raise ModelError("busy", category="unavailable", retryable=True)

        adapter = LocalModelAdapter(base_url="http://127.0.0.1:9/v1", model="x",
                                    max_attempts=4, retry_delay=0.0,
                                    transport=transport)
        with self.assertRaises(ModelError):
            adapter.complete(ModelRequest(messages=[ModelMessage("user", "x")]))
        self.assertEqual(calls["n"], 4)

    def test_discover_models_lists_server_models(self):
        # The scripted server's /v1/models GET returns 501 from BaseHTTPRequestHandler;
        # discovery must fail cleanly rather than raise.
        result = discover_models(self.server.url, timeout=0.5)
        self.assertIn("reachable", result)
        self.assertIsInstance(result["models"], list)


class TestModelAssistantValidation(unittest.TestCase):
    def _valid_responses(self, best_id, candidate_id="model-mock-0"):
        return [
            json.dumps({"problem_summary": "constrained design",
                        "key_constraints": ["g1 <= 0", "g2 <= 0"],
                        "uncertainties": []}),
            json.dumps({"hypotheses": ["optimum is near (1, 2)"]}),
            json.dumps({"experiments": ["evaluate the proposed point"]}),
            json.dumps({"candidates": [
                {"values": {"x1": 1.0, "x2": 2.0},
                 "rationale": "analytic optimum candidate"}]}),
            json.dumps({"summary": "computed evidence favors " + best_id,
                        "agrees_with_evidence": True,
                        "best_candidate_id": best_id}),
            json.dumps({"candidate_id": best_id,
                        "explanation": "feasible with the best evaluated objective"}),
            json.dumps({"root_causes": ["the best ranked candidate has the lowest objective"],
                        "confidence": "medium",
                        "evidence_refs": [best_id]}),
            json.dumps({"summary": "Advisory report for " + best_id,
                        "best_candidate_id": best_id,
                        "abstain": False}),
        ]

    def test_valid_model_candidate_is_evaluated_and_ranked(self):
        adapter = MockModelAdapter(responses=self._valid_responses("model-mock-0"))
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        consent = result["extensions"]["ai_assistance"]
        self.assertEqual(consent["provider"], "mock")
        self.assertTrue(consent["mock"])
        self.assertFalse(consent["real_inference"])
        self.assertEqual(len(consent["accepted_model_candidates"]), 1)
        accepted = consent["accepted_model_candidates"][0]
        self.assertTrue(accepted["verified_by_domain"])
        self.assertEqual(result["final"]["best"]["candidate_id"], "model-mock-0")
        self.assertAlmostEqual(result["final"]["best"]["objective"], 0.0, places=6)
        for stage in consent["stages"].values():
            self.assertEqual(stage["status"], "accepted_advisory")
            self.assertTrue(stage["ai_generated"])
            self.assertFalse(stage["verified_by_domain"])
        self.assertEqual(consent["final_report_status"], "accepted_advisory")
        self.assertIsNotNone(consent["final_report"])
        self.assertFalse(consent["final_report"]["verified_by_domain"])
        # Mock inference is never reported as real.
        self.assertFalse(consent["real_inference"])
        # Every request used structured output mode.
        self.assertTrue(all(req.response_format == "json" for req in adapter.calls))
        self.assertEqual(len(adapter.calls), 8)

    def test_out_of_bounds_candidate_rejected(self):
        responses = [
            json.dumps({"problem_summary": "p", "key_constraints": [],
                        "uncertainties": []}),
            json.dumps({"hypotheses": ["h"]}),
            json.dumps({"experiments": ["e"]}),
            json.dumps({"candidates": [
                {"values": {"x1": 99.0, "x2": 2.0}, "rationale": "bad"}]}),
        ]
        responses += self._valid_responses("cand-00000")[4:]
        # Replace evidence/explanation/report stages to match the baseline best.
        baseline = run_domain("engineering", seed=1, n_candidates=5)
        best_id = baseline["final"]["best"]["candidate_id"]
        responses = responses[:4] + self._valid_responses(best_id)[4:]
        adapter = MockModelAdapter(responses=responses)
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        consent = result["extensions"]["ai_assistance"]
        outcome = consent["proposal_outcomes"][0]
        self.assertFalse(outcome["accepted"])
        self.assertIn("outside bounds", outcome["reason"])
        self.assertEqual(consent["accepted_model_candidates"], [])
        self.assertEqual(result["final"]["best"]["candidate_id"], best_id)

    def test_infeasible_candidate_rejected_by_evaluator(self):
        responses = [
            json.dumps({"problem_summary": "p", "key_constraints": [],
                        "uncertainties": []}),
            json.dumps({"hypotheses": ["h"]}),
            json.dumps({"experiments": ["e"]}),
            json.dumps({"candidates": [
                {"values": {"x1": -2.0, "x2": -2.0}, "rationale": "outside constraints"}]}),
        ]
        baseline = run_domain("engineering", seed=1, n_candidates=5)
        best_id = baseline["final"]["best"]["candidate_id"]
        responses += self._valid_responses(best_id)[4:]
        adapter = MockModelAdapter(responses=responses)
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        outcome = result["extensions"]["ai_assistance"]["proposal_outcomes"][0]
        self.assertFalse(outcome["accepted"])
        self.assertTrue(outcome["evaluation"]["verified_by_domain"])
        self.assertFalse(outcome["evaluation"]["feasible"])
        self.assertIn("rejected", outcome["reason"])

    def test_malformed_candidate_rejected(self):
        responses = [
            json.dumps({"problem_summary": "p", "key_constraints": [],
                        "uncertainties": []}),
            json.dumps({"hypotheses": ["h"]}),
            json.dumps({"experiments": ["e"]}),
            json.dumps({"candidates": [
                {"values": {"x1": "not-a-number", "x2": 1.0}, "rationale": "bad"}]}),
        ]
        baseline = run_domain("engineering", seed=1, n_candidates=5)
        best_id = baseline["final"]["best"]["candidate_id"]
        responses += self._valid_responses(best_id)[4:]
        adapter = MockModelAdapter(responses=responses)
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        outcome = result["extensions"]["ai_assistance"]["proposal_outcomes"][0]
        self.assertFalse(outcome["accepted"])
        self.assertIn("not a finite number", outcome["reason"])

    def test_inconsistent_report_rejected_and_core_result_preserved(self):
        baseline = run_domain("engineering", seed=1, n_candidates=5)
        best_id = baseline["final"]["best"]["candidate_id"]
        responses = [
            json.dumps({"problem_summary": "p", "key_constraints": [],
                        "uncertainties": []}),
            json.dumps({"hypotheses": ["h"]}),
            json.dumps({"experiments": ["e"]}),
            json.dumps({"candidates": []}),
            json.dumps({"summary": "claim", "agrees_with_evidence": True,
                        "best_candidate_id": "fabricated-id"}),
            json.dumps({"candidate_id": best_id, "explanation": "ok"}),
            json.dumps({"root_causes": ["ranked candidate"], "confidence": "low",
                        "evidence_refs": [best_id]}),
            json.dumps({"summary": "wrong best", "best_candidate_id": best_id,
                        "abstain": True}),
        ]
        adapter = MockModelAdapter(responses=responses)
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        consent = result["extensions"]["ai_assistance"]
        self.assertEqual(consent["stages"]["evidence_interpretation"]["status"],
                         "rejected_inconsistent")
        self.assertEqual(consent["final_report_status"], "rejected_inconsistent")
        self.assertIsNone(consent["final_report"])
        self.assertEqual(result["final"]["best"]["candidate_id"], best_id)
        self.assertFalse(result["final"]["abstain"])

    def test_invalid_json_and_missing_keys_fall_back_without_crashing(self):
        adapter = MockModelAdapter(responses=["not json", "{}", "[]"])
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        consent = result["extensions"]["ai_assistance"]
        self.assertEqual(consent["stage_summary"].get("rejected_invalid_response"), 8)
        self.assertIn("best", result["final"])
        self.assertIsNone(consent["final_report"])

    def test_unknown_candidate_explanation_rejected(self):
        baseline = run_domain("engineering", seed=1, n_candidates=5)
        best_id = baseline["final"]["best"]["candidate_id"]
        responses = self._valid_responses(best_id)[:5]
        responses.append(json.dumps({"candidate_id": "not-ranked",
                                     "explanation": "made up"}))
        responses.append(json.dumps({"root_causes": ["cause"], "confidence": "low",
                                     "evidence_refs": [best_id]}))
        responses.append(json.dumps({"summary": "ok",
                                     "best_candidate_id": best_id,
                                     "abstain": False}))
        adapter = MockModelAdapter(responses=responses)
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        stage = result["extensions"]["ai_assistance"]["stages"]["candidate_explanation"]
        self.assertEqual(stage["status"], "rejected_inconsistent")

    def test_root_cause_overconfidence_and_unknown_refs_rejected(self):
        from chaosmind.unified.registry import get_domain
        problem = get_domain("engineering").build_problem()
        adapter = MockModelAdapter(responses=[
            json.dumps({"summary": "insufficient evidence",
                        "agrees_with_evidence": True,
                        "best_candidate_id": None}),
            json.dumps({"candidate_id": "missing", "explanation": "none"}),
            json.dumps({"root_causes": ["guessed cause"], "confidence": "high",
                        "evidence_refs": []}),
            json.dumps({"summary": "abstain", "best_candidate_id": None,
                        "abstain": True}),
        ])
        assistant = ModelAssistant(adapter)
        post = assistant.post_solution(
            problem, ranked=[],
            explanation={"abstain": True, "reason": "Insufficient evidence."},
            uncertainty={"n_evaluated": 0, "n_feasible": 0,
                         "evidence_sufficient": False, "contradictions": []})
        stages = post["stages"]
        self.assertEqual(stages["root_cause_analysis"]["status"],
                         "rejected_inconsistent")
        self.assertIn("high confidence",
                      stages["root_cause_analysis"]["validation"]["inconsistency"])
        self.assertEqual(stages["candidate_explanation"]["status"],
                         "rejected_inconsistent")
        self.assertEqual(post["final_report_status"], "accepted_advisory")
        self.assertEqual(post["final_report"]["abstain"], True)

    def test_failing_adapter_degrades_gracefully(self):
        adapter = MockModelAdapter(fail="server down")
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        info = result["extensions"]["model"]
        self.assertEqual(info["status"], "failed")
        consent = result["extensions"]["ai_assistance"]
        self.assertTrue(all(s["status"] == "failed" for s in consent["stages"].values()))
        self.assertIn("best", result["final"])
        self.assertFalse(result["final"]["abstain"])

    def test_timeout_fallback_preserves_core_result(self):
        def transport(url, payload, timeout):
            raise TimeoutError("simulated timeout")

        adapter = LocalModelAdapter(base_url="http://127.0.0.1:9/v1", model="x",
                                    max_attempts=1, retry_delay=0.0,
                                    transport=transport)
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        consent = result["extensions"]["ai_assistance"]
        statuses = {stage["status"] for stage in consent["stages"].values()}
        self.assertEqual(statuses, {"failed"})
        categories = {stage.get("error_category") for stage in consent["stages"].values()}
        self.assertEqual(categories, {"timeout"})
        self.assertIn("best", result["final"])

    def test_unavailable_adapter_reports_unavailable(self):
        adapter = LocalModelAdapter(base_url="", model="")
        result = run_domain("engineering", seed=1, n_candidates=5, model=adapter)
        info = result["extensions"]["model"]
        self.assertEqual(info["status"], "unavailable")
        self.assertFalse(info["attempted"])
        self.assertNotIn("ai_assistance", result["extensions"])
        self.assertIn("best", result["final"])

    def test_unsupported_capability_is_reported(self):
        class NoChatAdapter(ModelAdapter):
            name = "nochat"

            def capabilities(self):
                return ModelCapability(name="nochat", available=True,
                                       capabilities=["embeddings"], model="x")

            def complete(self, request):
                raise AssertionError("must not be called")

        result = run_domain("engineering", seed=1, n_candidates=5,
                            model=NoChatAdapter())
        info = result["extensions"]["model"]
        self.assertEqual(info["status"], "unsupported_capability")
        self.assertFalse(info["attempted"])
        self.assertIn("best", result["final"])

    def test_missing_named_adapter_fails_without_breaking_core(self):
        result = run_domain("engineering", seed=1, n_candidates=5, model="missing")
        self.assertEqual(result["extensions"]["model"]["status"], "failed")
        self.assertIn("best", result["final"])

    def test_cross_domain_with_model_fallback_and_success(self):
        baseline = run_calibrated_setpoint_workflow(seed=2, target_response=10.0)
        best_id = baseline["engineering"]["final"]["best"]["candidate_id"]
        responses = [
            json.dumps({"problem_summary": "setpoint", "key_constraints": ["0 <= x <= 9"],
                        "uncertainties": []}),
            json.dumps({"hypotheses": ["x near optimum"]}),
            json.dumps({"experiments": ["evaluate analytic optimum"]}),
            json.dumps({"candidates": [
                {"values": {"x": 1.0}, "rationale": "proposal"}]}),
            json.dumps({"summary": "evidence reviewed", "agrees_with_evidence": True,
                        "best_candidate_id": best_id}),
            json.dumps({"candidate_id": best_id, "explanation": "explain"}),
            json.dumps({"root_causes": ["calibration and design objective"],
                        "confidence": "medium", "evidence_refs": [best_id]}),
            json.dumps({"summary": "advisory", "best_candidate_id": best_id,
                        "abstain": False}),
        ]
        # Use a proposal that duplicates the analytic optimum value.
        from chaosmind.models import MockModelAdapter as _Mock
        baseline_response = baseline
        calib = baseline_response["calibration"]
        x_star = (10.0 - calib["b"]) / calib["a"]
        responses[3] = json.dumps({"candidates": [
            {"values": {"x": x_star}, "rationale": "analytic optimum"}]})
        adapter = _Mock(responses=responses)
        result = run_calibrated_setpoint_workflow(seed=2, target_response=10.0,
                                                  model=adapter)
        self.assertEqual(result["status"], "completed")
        ext = result["extensions"]
        self.assertEqual(ext["model"]["status"], "completed")
        self.assertIn("ai_assistance", ext)
        self.assertEqual(result["engineering"]["final"]["best"]["candidate_id"], best_id)
        unavailable = LocalModelAdapter(base_url="", model="")
        fallback = run_calibrated_setpoint_workflow(seed=2, target_response=10.0,
                                                    model=unavailable)
        self.assertEqual(fallback["status"], "completed")
        self.assertEqual(fallback["extensions"]["model"]["status"], "unavailable")


class TestLanguageAnalyzers(unittest.TestCase):
    def test_python_analyzer_detects_structural_findings(self):
        code = (
            "def f(items=[]):\n"
            "    # TODO fix this\n"
            "    try:\n"
            "        return items == None\n"
            "    except:\n"
            "        return []\n"
        )
        result = analyze_source_text("sample.py", code)
        self.assertEqual(result["language"], "python")
        self.assertTrue(result["parse_ok"])
        self.assertFalse(result["fallback"])
        counts = result["finding_counts"]
        self.assertGreaterEqual(counts.get("todo_marker", 0), 1)
        self.assertGreaterEqual(counts.get("mutable_default", 0), 1)
        self.assertGreaterEqual(counts.get("bare_except", 0), 1)
        self.assertGreaterEqual(counts.get("comparison_to_none", 0), 1)
        self.assertGreater(result["suspicious_score"], 0)

    def test_python_syntax_error_reported(self):
        result = analyze_source_text("broken.py", "def f(:\n  pass\n")
        self.assertFalse(result["parse_ok"])
        self.assertIn("syntax_error", result)

    def test_generic_fallback_not_claimed_as_language(self):
        result = analyze_source_text("notes.txt", "# TODO fix\n")
        self.assertEqual(result["language"], "generic-text")
        self.assertTrue(result["fallback"])
        self.assertNotIn("generic-text", registered_languages())
        self.assertIn("python", registered_languages())

    def test_generic_domain_uses_python_findings_in_static_score(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "buggy.py").write_text(
                "# BUG: broken handler\n"
                "def handler(x):\n"
                "    try:\n"
                "        return 10 / x\n"
                "    except:\n"
                "        return 0\n",
                encoding="utf-8")
            Path(td, "clean.py").write_text(
                "def add(a, b):\n    return a + b\n", encoding="utf-8")
            Path(td, "tests.py").write_text(
                "from .buggy import handler\n"
                "def test_handler():\n    assert handler(2) == 5\n",
                encoding="utf-8")
            domain = GenericDebuggingDomain(td)
            diag = domain.diagnose_static()
            self.assertEqual(diag["final_diagnosis"]["best_source"], "buggy.py")
            analysis = diag["language_analysis"]["buggy.py"]
            self.assertGreater(analysis["suspicious_score"], 0)
            self.assertTrue(analysis["parse_ok"])

    def test_c_analyzer_if_pycparser_available(self):
        try:
            import pycparser  # noqa: F401
        except Exception:
            self.skipTest("pycparser not installed")
        code = (
            "int copy(char *dst, char *src) {\n"
            "    strcpy(dst, src);\n"
            "    return 0;\n"
            "}\n"
        )
        result = analyze_source_text("unsafe.c", code)
        self.assertEqual(result["language"], "c")
        self.assertTrue(result["parse_ok"])
        self.assertIn("c", registered_languages())
        self.assertTrue(any(f["kind"] == "unsafe_function_call"
                            for f in result["findings"]))
        self.assertGreater(result["suspicious_score"], 0)

    def test_c_files_are_ingested_and_analyzed(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "unsafe.c").write_text(
                "int add(int a, int b) { return a + b; }\n", encoding="utf-8")
            domain = GenericDebuggingDomain(td)
            self.assertIn("unsafe.c", domain.project.source_files)
            diag = domain.diagnose_static()
            self.assertIn("unsafe.c", diag["language_analysis"])


class TestPython310StaticSyntax(unittest.TestCase):
    def test_source_and_tests_parse_with_310_feature_version(self):
        root = Path(__file__).resolve().parents[1]
        files = list((root / "src").rglob("*.py"))
        files += [p for p in (root / "tests").glob("test_*.py")]
        files += [p for p in (root / "tests").glob("*.py") if p.name != "_scratch.py"]
        failures = []
        for path in files:
            try:
                text = path.read_text(encoding="utf-8")
                ast.parse(text, filename=str(path), feature_version=(3, 10))
            except SyntaxError as exc:
                failures.append("%s: %s" % (path, exc))
            except (UnicodeDecodeError, OSError):
                continue
        self.assertEqual(failures, [])


def _real_model_available():
    if os.environ.get("CHAOSMIND_RUN_REAL_MODEL") != "1":
        return False
    url = os.environ.get("CHAOSMIND_LOCAL_MODEL_URL", "")
    model = os.environ.get("CHAOSMIND_LOCAL_MODEL_NAME", "")
    if not url or not model:
        return False
    try:
        info = discover_models(url, timeout=2.0)
    except Exception:
        return False
    return bool(info.get("reachable")) and model in info.get("models", [])


@unittest.skipUnless(_real_model_available(),
                     "real local model tests require CHAOSMIND_RUN_REAL_MODEL=1 and a reachable model")
class TestRealLocalModel(unittest.TestCase):
    def test_real_discovery_and_structured_inference(self):
        info = discover_models()
        self.assertTrue(info["reachable"])
        self.assertTrue(info["models"])
        model = os.environ["CHAOSMIND_LOCAL_MODEL_NAME"]
        self.assertIn(model, info["models"])
        adapter = LocalModelAdapter()
        response = adapter.complete(ModelRequest(
            messages=[ModelMessage("user", 'Reply with JSON: {"status":"ok"}')],
            max_tokens=32, timeout_seconds=30.0, response_format="json"))
        valid = validate_structured_output(response, ["status"])
        self.assertTrue(valid["valid"], valid["errors"])
        self.assertEqual(response.provider, "local")
        self.assertNotIn("mock", response.metadata)

    def test_real_solve_and_missing_model_fallback(self):
        result = run_domain("engineering", seed=1, n_candidates=20, model="local")
        info = result["extensions"]["model"]
        self.assertEqual(info["status"], "completed")
        self.assertEqual(info["provider"], "local")
        self.assertTrue(info["real_inference"])
        self.assertFalse(info["mock"])
        assistance = result["extensions"]["ai_assistance"]
        self.assertGreaterEqual(assistance["calls"], 8)
        executed = [s for s in assistance["stages"].values() if s.get("executed")]
        self.assertTrue(executed)
        for cand in assistance["accepted_model_candidates"]:
            self.assertTrue(cand["verified_by_domain"])
        if assistance["final_report"] is not None:
            self.assertEqual(assistance["final_report"]["best_candidate_id"],
                             result["final"]["best"]["candidate_id"])
            self.assertFalse(assistance["final_report"]["verified_by_domain"])
        # Unknown model at a real server must fail and fall back.
        bad = LocalModelAdapter(model="definitely-not-installed-model",
                                max_attempts=1, retry_delay=0.0, timeout=10.0)
        fallback = run_domain("engineering", seed=1, n_candidates=5, model=bad)
        self.assertEqual(fallback["extensions"]["model"]["status"], "failed")
        self.assertIn("best", fallback["final"])


if __name__ == "__main__":
    unittest.main()
