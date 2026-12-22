import util

def test_total_values():
    assert util.total([1, 2]) == 5

def test_normalize_value():
    assert util.normalize(3) == 4
