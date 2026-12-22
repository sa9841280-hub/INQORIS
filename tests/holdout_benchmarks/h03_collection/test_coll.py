import coll

def test_first_value():
    assert coll.first([1, 2, 3]) == 1

def test_empty_first():
    assert coll.first([]) is None

def test_total_value():
    assert coll.total([1, 2, 3]) == 6
