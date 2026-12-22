import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from mypkg.core import greet
def test_greet(): assert greet(1)=="hi 1"
