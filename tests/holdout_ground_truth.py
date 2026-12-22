"""Evaluation-only ground truth for held-out benchmark fixtures.

NOT imported by the diagnosis engine.
"""

HOLDOUT_GROUND_TRUTH = {
    "h01_arith": {"defects": [("calc.py", "alpha")], "category": "arithmetic", "expected_abstain": False},
    "h02_boundary": {"defects": [("rng.py", "clamp")], "category": "boundary", "expected_abstain": False},
    "h03_collection": {"defects": [("coll.py", "total")], "category": "collection", "expected_abstain": False},
    "h04_exception": {"defects": [("exc.py", "divide")], "category": "exception", "expected_abstain": False},
    "h05_state": {"defects": [("state.py", "clear")], "category": "state", "expected_abstain": False},
    "h06_indirect": {"defects": [("calc.py", "_combine")], "category": "indirect", "expected_abstain": False},
    "h07_shared": {"defects": [("util.py", "normalize")], "category": "shared_helper", "expected_abstain": False},
    "h08_multi": {"defects": [("ops.py", "inc"), ("ops.py", "dec")], "category": "multi_defect", "expected_abstain": False},
    "h09_unrelated": {"defects": [("calc.py", "alpha")], "category": "unrelated_failure", "expected_abstain": False},
    "h10_passing": {"defects": [("calc.py", "alpha")], "category": "passing_defective_test", "expected_abstain": False},
    "h11_neutral": {"defects": [("core.py", "process_value")], "category": "neutral_names", "expected_abstain": False},
    "h12_generic": {"defects": [("mod.py", "run")], "category": "generic_names", "expected_abstain": False},
    "h13_srclayout": {"defects": [("src/mypkg/core.py", "transform")], "category": "src_layout", "expected_abstain": False},
    "h14_nested": {"defects": [("pkg/sub/math.py", "scale")], "category": "nested_layout", "expected_abstain": False},
    "h15_unittest": {"defects": [("worker.py", "work")], "category": "unittest_layout", "expected_abstain": False},
    "h16_state_counter": {"defects": [("counter.py", "inc")], "category": "state", "expected_abstain": False},
    "c01_clean_flat": {"defects": [], "category": "clean", "expected_abstain": True},
    "c02_clean_src": {"defects": [], "category": "clean", "expected_abstain": True},
    "c03_clean_nested": {"defects": [], "category": "clean", "expected_abstain": True},
    "c04_clean_unittest": {"defects": [], "category": "clean", "expected_abstain": True},
    "c05_clean_state": {"defects": [], "category": "clean", "expected_abstain": True},
    "c06_latent": {"defects": [("calc.py", "alpha")], "category": "latent_defect", "expected_abstain": True},
}