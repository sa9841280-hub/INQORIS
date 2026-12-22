import rng
def test_clamp_low(): assert rng.clamp(0,1,5)==1
def test_clamp_high(): assert rng.clamp(10,1,5)==5
def test_clamp_mid(): assert rng.clamp(3,1,5)==3
