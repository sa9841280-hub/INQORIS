import coll
def test_first(): assert coll.first([1,2,3])==1
def test_first_empty(): assert coll.first([]) is None
def test_total(): assert coll.total([1,2,3])==6
