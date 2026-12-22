import counter

def test_inc_values():
    c = counter.Counter()
    assert c.inc() == 1
    assert c.inc() == 2

def test_reset_value():
    c = counter.Counter()
    c.inc()
    c.reset()
    assert c.n == 0
