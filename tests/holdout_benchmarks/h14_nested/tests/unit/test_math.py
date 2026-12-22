import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pkg.sub import math

def test_scale_value():
    assert math.scale(3, 2) == 6

def test_offset_value():
    assert math.offset(5, 1) == 4
