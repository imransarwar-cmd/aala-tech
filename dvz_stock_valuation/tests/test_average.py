import unittest
if __package__:
    from ..models.average import weighted_costs
else:
    from average import weighted_costs


class TestAverage(unittest.TestCase):
    def test_weighted(self):
        self.assertEqual(weighted_costs([(1, 10, 10, 100, 1, 10), (1, 30, 30, 600, 1, 30)]), {1:17.5})

    def test_currency_and_pack(self):
        self.assertEqual(weighted_costs([(3, 2, 2, 100, .25, 20)]), {3:20})

    def test_skip_partial_return_and_invalid_rate(self):
        self.assertEqual(weighted_costs([(1, 3, 2, 90, 1, 2), (1, 3, 0, 90, 1, 0),
                                        (2, 1, 1, 40, 0, 1), (3, 5, 5, 100, 1, 5)]), {3:20})

    def test_separate_products(self):
        self.assertEqual(weighted_costs([(1, 1, 1, 2, 1, 1), (2, 2, 2, 8, 1, 2)]), {1:2, 2:4})


if __name__ == '__main__':
    unittest.main()
