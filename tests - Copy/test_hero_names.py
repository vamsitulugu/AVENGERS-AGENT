import unittest

import avengers_core as core

NAMES = {
    "IRON_MAN": ["iron", "tony", "stark", "tony stark", "iron man"],
    "CAPTAIN": ["captian", "captain", "america", "steve", "rogers", "steve rogers"],
    "SPIDER_MAN": ["spidy", "peeter", "parker", "peeter parker", "peter parker", "spidey"],
    "HULK": ["Robert", "Bruce", "Banner", "Robert Bruce Banner", "hulk"],
    "BLACK_WIDOW": ["widow", "natasa", "natasa romanva", "Natasha Romanoff", "black widow"],
}


class HeroNames(unittest.TestCase):
    def test_every_name_with_or_without_comma_or_greeting(self):
        for label, names in NAMES.items():
            for name in names:
                for said in (f"{name} open notepad", f"Hey {name}, open notepad", f"{name.title()}. Open notepad."):
                    got = core.parse_address(said)
                    self.assertEqual((got[0], got[1].lower()) if got else None, (label, "open notepad"), said)
                self.assertEqual(core.parse_address(name), (label, ""), name)

    def test_ordinary_sentences_are_not_names(self):
        for said in ("America is a big country", "iron the clothes", "banner design for my shop",
                     "open the file about Tony Stark", "stack the boxes", "Peter is my friend"):
            self.assertIsNone(core.parse_address(said), said)


if __name__ == "__main__":
    unittest.main()
