"""Static tests for the Phase 2 debugging demonstration."""

from .billing import apply_discount, safe_parse


def test_apply_discount():
    assert apply_discount(100.0, 10.0) == 90.0


def test_safe_parse():
    assert safe_parse("2.5") == 2.5
    assert safe_parse("bad") == 0.0
