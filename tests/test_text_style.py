import unittest

from t3_notifier.text_style import unicode_monospace


class UnicodeMonospaceTests(unittest.TestCase):
    def test_maps_ascii_letters_and_digits_to_mathematical_monospace(self):
        self.assertEqual(unicode_monospace("t3-avisos · 14 min"), "𝚝𝟹-𝚊𝚟𝚒𝚜𝚘𝚜 · 𝟷𝟺 𝚖𝚒𝚗")
        self.assertEqual(unicode_monospace("ABCxyz019"), "𝙰𝙱𝙲𝚡𝚢𝚣𝟶𝟷𝟿")

    def test_preserves_accents_punctuation_and_newlines(self):
        self.assertEqual(unicode_monospace("diseño · 5 s\nsigue!"), "𝚍𝚒𝚜𝚎ñ𝚘 · 𝟻 𝚜\n𝚜𝚒𝚐𝚞𝚎!")


if __name__ == "__main__":
    unittest.main()
