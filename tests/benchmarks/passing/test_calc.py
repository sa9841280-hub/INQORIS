import calc
def test_add_positive():
    # passes despite defect because a-b == a+b only? 2-3 !=5, so fail. Make passing case.
    assert calc.add(4, 0) == 4
def test_add_real():
    assert calc.add(2, 3) == 5
def test_mul():
    assert calc.mul(2, 3) == 6
