import unittest

def price(amount):
    return amount - 10 if amount > 100 else amount

class Invoice(unittest.TestCase):
    def test_high(self):
        self.assertEqual(price(150), 140)

    def test_boundary(self):
        self.assertEqual(price(100), 90)
