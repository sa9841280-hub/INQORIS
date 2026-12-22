import state
def test_inc():
    c=state.Counter(); assert c.inc()==1; assert c.inc()==2
def test_reset():
    c=state.Counter(); c.inc(); c.reset(); assert c.n==0
