import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import mypkg.core as core

def test_transform_value():
    assert core.transform(4) == 5

def test_adjust_value():
    assert core.adjust(2, 3) == 5
