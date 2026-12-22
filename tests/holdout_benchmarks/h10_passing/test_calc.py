import calc

def test_alpha_zero():
    assert calc.alpha(4, 0) == 4

def test_alpha_real():
    assert calc.alpha(2, 3) == 5

def test_beta_value():
    assert calc.beta(2, 3) == 6
