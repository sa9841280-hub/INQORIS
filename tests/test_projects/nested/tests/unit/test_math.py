import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from pkg.sub.math import total
def test_total(): assert total([1,2,3])==6
