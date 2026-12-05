import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from download_range import select_range
class RangeTests(unittest.TestCase):
    def test_ranges(self):
        self.assertIsNone(select_range(100,None))
        self.assertEqual(select_range(100,'bytes=10-'),(10,99))
        self.assertEqual(select_range(100,'bytes=-20'),(80,99))
        self.assertEqual(select_range(100,'bytes=10-200'),(10,99))
        for v in ('bytes=100-','bytes=20-10','bytes=-0','bytes=0-1,3-4','abc'):
            with self.assertRaises(ValueError):select_range(100,v)
        with self.assertRaises(ValueError):select_range(0,'bytes=0-')
