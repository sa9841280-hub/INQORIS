import exc

def test_divide_normal():
    assert exc.divide(6, 2) == 3

def test_divide_zero():
    try:
        exc.divide(5, 0)
    except ZeroDivisionError:
        pass
