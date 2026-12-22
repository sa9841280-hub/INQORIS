"""Tests for the program graph and cross-file evidence."""

import os
import unittest

from chaosmind.analysis.cross_file import analyze_program, validate_input
from chaosmind.analysis.program_graph import build_program_graph

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "cross_file", "dev")


def _program(case_id):
    return os.path.join(FIXTURES, case_id, "program")


def _files(case_id):
    root = _program(case_id)
    return sorted(name for name in os.listdir(root) if name.endswith(".py"))


def _report(case_id):
    root = _program(case_id)
    return analyze_program(root, _files(case_id))


def _graph(case_id):
    root = _program(case_id)
    return build_program_graph(root, _files(case_id))


class TestGraphConstruction(unittest.TestCase):
    def test_nodes_and_edges_have_paths_and_lines(self):
        graph = _graph("case_02")
        self.assertGreater(len(graph.nodes), 0)
        self.assertGreater(len(graph.edges), 0)
        for node in graph.nodes.values():
            self.assertTrue(node["path"].endswith(".py"))
            self.assertGreaterEqual(node["line"], 1)
        for edge in graph.edges:
            if edge["resolved"]:
                self.assertTrue(edge["path"].endswith(".py"))
                self.assertGreaterEqual(edge["line"], 1)

    def test_import_alias_resolves_to_imported_function(self):
        graph = _graph("case_06")
        binding = graph.analysis["import_bindings"]["logic"]["merge"]
        self.assertEqual(binding["kind"], "function")
        self.assertEqual(binding["target_module"], "ops")
        self.assertEqual(binding["target_name"], "combine")
        resolved = [edge for edge in graph.edges
                    if edge["kind"] == "calls" and edge["resolved"]]
        self.assertEqual(len(resolved), 1)
        target = graph.nodes[resolved[0]["target"]]
        self.assertEqual(target["path"], "ops.py")
        self.assertEqual(target["name"], "combine")

    def test_parameter_to_argument_mapping(self):
        graph = _graph("case_02")
        mapping = [edge for edge in graph.edges if edge["kind"] == "passes_argument"]
        pairs = {(edge["data"]["parameter"], edge["data"]["argument"])
                 for edge in mapping}
        self.assertIn(("left", "right"), pairs)
        self.assertIn(("right", "left"), pairs)

    def test_return_to_call_site_mapping(self):
        graph = _graph("case_01")
        return_nodes = [node for node in graph.nodes.values()
                        if node["kind"] == "return" and node["path"] == "fmt.py"]
        self.assertEqual(len(return_nodes), 1)
        self.assertEqual(return_nodes[0]["path"], "fmt.py")
        self.assertEqual(return_nodes[0]["data"]["family"], "text")
        calls = [call for call in graph.analysis["calls"] if call["callee_id"]]
        self.assertEqual(calls[0]["callee_path"], "fmt.py")
        self.assertEqual(calls[0]["line"], 5)

    def test_imported_variable_use_references_target_symbol(self):
        graph = _graph("case_05")
        edges = [edge for edge in graph.edges if edge["kind"] == "references"]
        self.assertEqual(len(edges), 1)
        target = graph.nodes[edges[0]["target"]]
        self.assertEqual(target["path"], "config.py")
        self.assertEqual(target["name"], "value")

    def test_unresolved_dynamic_import_is_explicit(self):
        graph = _graph("case_08")
        reasons = {edge["reason"] for edge in graph.unresolved}
        self.assertIn("dynamic_import", reasons)

    def test_ambiguous_call_target_is_not_guessed(self):
        graph = _graph("case_09")
        call_edges = [edge for edge in graph.unresolved if edge["kind"] == "calls"]
        self.assertEqual(len(call_edges), 1)
        self.assertEqual(call_edges[0]["reason"], "ambiguous_target")
        self.assertEqual(len(call_edges[0]["data"]["candidates"]), 2)

    def test_circular_import_is_recorded_once(self):
        graph = _graph("case_07")
        self.assertEqual(len(graph.cycles), 1)
        self.assertEqual(len(graph.cycles[0]), 2)

    def test_duplicate_import_edges_do_not_break_resolution(self):
        graph = _graph("case_10")
        unresolved_calls = [edge for edge in graph.unresolved
                            if edge["kind"] == "calls"]
        self.assertTrue(all(edge["reason"] != "ambiguous_target"
                            for edge in unresolved_calls))


class TestCrossFileEvidence(unittest.TestCase):
    def test_return_type_use_has_ordered_chain(self):
        report = _report("case_01")
        evidence = [item for item in report.evidence
                    if item.evidence_type == "cross_file_return_type_use"]
        self.assertEqual(len(evidence), 1)
        chain = evidence[0].chain
        self.assertEqual(len(chain), 3)
        self.assertEqual(chain[0]["path"], "fmt.py")
        self.assertEqual(chain[0]["line"], 2)
        self.assertEqual(chain[1]["path"], "logic.py")
        self.assertEqual(chain[1]["line"], 5)
        self.assertEqual(chain[2]["path"], "logic.py")

    def test_argument_swap_requires_cross_file_resolution(self):
        report = _report("case_02")
        types = {item.evidence_type for item in report.evidence}
        self.assertIn("cross_file_argument_swap", types)
        self.assertEqual(report.candidates[0]["component"], "logic.py::apply")

    def test_imported_reassignment_chain(self):
        report = _report("case_05")
        evidence = [item for item in report.evidence
                    if item.evidence_type == "cross_file_imported_reassignment"]
        self.assertEqual(len(evidence), 1)
        self.assertEqual(len(evidence[0].chain), 4)
        self.assertEqual(evidence[0].chain[2]["path"], "logic.py")
        self.assertEqual(evidence[0].chain[2]["line"], 1)
        self.assertEqual(evidence[0].chain[3]["line"], 5)
        self.assertEqual(report.candidates[0]["component"], "logic.py::run")

    def test_clean_programs_abstain(self):
        for case_id in ("case_06", "case_07", "case_10"):
            report = _report(case_id)
            self.assertTrue(report.abstain, msg=case_id)
            self.assertEqual(report.evidence, [], msg=case_id)

    def test_ambiguous_program_abstains(self):
        report = _report("case_09")
        self.assertTrue(report.abstain)
        self.assertIn("no static evidence", report.reason)

    def test_evidence_is_deduplicated(self):
        report = _report("case_05")
        ids = [item.evidence_id for item in report.evidence]
        self.assertEqual(len(ids), len(set(ids)))

    def test_graph_stats_are_recorded(self):
        report = _report("case_02")
        self.assertIsNotNone(report.graph)
        for key in ("nodes", "edges", "unresolved_edges", "cycles",
                    "max_chain_length", "candidate_count", "source_files"):
            self.assertIn(key, report.graph)
        self.assertEqual(report.graph["source_files"], len(_files("case_02")))

    def test_deterministic_output(self):
        first = _report("case_02").to_dict()
        second = _report("case_02").to_dict()
        self.assertEqual(first, second)

    def test_input_guard_rejects_ground_truth(self):
        with self.assertRaises(ValueError):
            validate_input({"case_id": "x", "snapshot_root": _program("case_01"),
                            "source_files": ["logic.py"],
                            "ground_truth": {"defect_file": "logic.py"}})


if __name__ == "__main__":
    unittest.main()
