import unittest
import worker

class TestWorker(unittest.TestCase):
    def test_work_value(self):
        self.assertEqual(worker.work(3), 7)

    def test_check_value(self):
        self.assertEqual(worker.check(3), 4)

if __name__ == "__main__":
    unittest.main()
