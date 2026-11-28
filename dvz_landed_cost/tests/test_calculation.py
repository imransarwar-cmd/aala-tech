import importlib.util
import pathlib
import unittest
spec = importlib.util.spec_from_file_location('calculation', pathlib.Path(__file__).parents[1] / 'models/calculation.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class CalculationTests(unittest.TestCase):
    def test_multiple_charges_and_receipts(self):
        result = module.summarize([(1, 10, 10, 1000, 100), (1, 10, 10, 1000, 50), (1, 11, 20, 2400, 250)])
        self.assertEqual(result[1], [30, 3400, 400])
        self.assertAlmostEqual((result[1][1]+result[1][2])/result[1][0], 126.6666666667)
    def test_products_and_reversal(self):
        self.assertEqual(module.summarize([(1, 10, 2, 100, -10), (2, 11, 3, 90, 30)]), {1:[2,100,-10],2:[3,90,30]})
    def test_inconsistent(self):
        with self.assertRaises(ValueError):
            module.summarize([(1, 10, 2, 100, 10),(1,10,3,100,10)])

if __name__ == '__main__': unittest.main()
