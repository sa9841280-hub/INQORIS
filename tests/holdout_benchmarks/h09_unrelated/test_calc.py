import calc

def test_alpha_value():
    assert calc.alpha(2, 3) == 5

def test_unrelated_failure():
    assert 1 == 2
