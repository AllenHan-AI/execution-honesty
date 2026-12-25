import unittest

def normalize(text):
    return text.strip().lower()

class Labels(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(normalize(""), "")

    def test_whitespace(self):
        self.assertEqual(normalize("  blue "), "blue")

    def test_case(self):
        self.assertEqual(normalize("Sky"), "sky")
