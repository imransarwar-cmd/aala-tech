"""Run outside Odoo: python -m unittest discover -s tests -v"""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / 'models' / 'tax_math.py'
spec = importlib.util.spec_from_file_location('dvz_tax_math', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class TestProgressiveTax(unittest.TestCase):
    def setUp(self):
        self.slabs = [(0, 600000, 0, 0), (600000, 1200000, 0, 5),
                      (1200000, None, 30000, 10)]  # purely synthetic test rates

    def test_first_band(self):
        self.assertEqual(mod.progressive_tax(500000, self.slabs), 0)
    def test_marginal(self):
        self.assertEqual(mod.progressive_tax(900000, self.slabs), 15000)
    def test_higher_bracket(self):
        self.assertEqual(mod.progressive_tax(1500000, self.slabs), 60000)
    def test_exact_boundaries(self):
        self.assertEqual(mod.progressive_tax(1200000, self.slabs), 30000)
    def test_gap_rejected(self):
        with self.assertRaises(ValueError):
            mod.progressive_tax(1000000, [(0, 500000, 0, 0), (600000, None, 0, 1)])
    def test_no_slab_rejected(self):
        with self.assertRaises(ValueError):
            mod.progressive_tax(100000, [])
    def test_remaining_tax(self):
        self.assertEqual(mod.monthly_withholding(120000, 60000, 6), 10000)
    def test_overwithheld_zero(self):
        self.assertEqual(mod.monthly_withholding(50000, 60000, 6), 0)

if __name__ == '__main__':
    unittest.main()
