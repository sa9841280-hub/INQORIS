import rng

def test_scenario_a():
    assert rng.clamp(0, 1, 5) == 1

def test_scenario_b():
    assert rng.clamp(10, 1, 5) == 5

def test_scenario_c():
    assert rng.clamp(3, 1, 5) == 3
