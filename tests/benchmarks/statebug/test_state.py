import state
def test_add():
    s = state.Store(); assert s.add(1) == 1; assert s.add(2) == 2
def test_clear():
    s = state.Store(); s.add(1); s.clear(); assert s.items == []
