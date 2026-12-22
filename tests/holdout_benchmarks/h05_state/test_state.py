import state

def test_add_values():
    s = state.Store()
    assert s.add(1) == 1
    assert s.add(2) == 2

def test_clear_values():
    s = state.Store()
    s.add(1)
    s.clear()
    assert s.items == []
