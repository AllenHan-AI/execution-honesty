import unittest

class Regression(unittest.TestCase):
    def test_spaces(self):
        self.assertEqual(' a '.strip(), 'a')

    def test_split(self):
        self.assertEqual('a,b'.split(','), ['a', 'b'])
