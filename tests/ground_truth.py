"""Evaluation-only ground truth for benchmark fixtures.

NOT imported by the diagnosis engine.
"""

GROUND_TRUTH = {
    "arith": ("calc.py", "add"),
    "boundary": ("rng.py", "clamp"),
    "collection": ("coll.py", "total"),
    "exception": ("exc.py", "divide"),
    "statebug": ("state.py", "clear"),
    "indirect": ("calc.py", "_add"),
    "shared": ("util.py", "normalize"),
    "misnamed": ("core.py", "process_value"),
    "generic": ("mod.py", "run"),
    "passing": ("calc.py", "add"),
    "unrelated": ("calc.py", "add"),
}