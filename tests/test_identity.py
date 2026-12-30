import unittest

from team import identity as I


class IdentityTests(unittest.TestCase):
    def test_story_questions_reach_the_right_hero(self):
        for text, current, want in [
            ("Spider-Man, who is MJ?", None, ("SPIDER_MAN", "love")),
            ("tell me your love story", "HULK", ("HULK", "love")),
            ("hulk tell me about you and natasa love", None, ("HULK", "love")),
            ("who is MJ", None, ("SPIDER_MAN", "love")),
            ("tell me about Black Widow's family", None, ("BLACK_WIDOW", "family")),
            ("iron man, who are you", None, ("IRON_MAN", None)),
            ("captain do you have a girlfriend", None, ("CAPTAIN", "love")),
        ]:
            self.assertEqual(I.detect(text, current), want, text)

    def test_commands_are_left_alone(self):
        for text in ["open notepad", "search who is Tony Stark", "play spider man videos", "hulk close chrome",
                     "what is the time", "add a task to call mom", "who is the prime minister of India", "how are you"]:
            self.assertIsNone(I.detect(text, "HULK"), text)

    def test_every_hero_has_every_topic(self):
        keys = {"who"} | {k for k, _ in I.TOPICS}
        for hero, story in I.STORIES.items():
            self.assertEqual(set(story), keys, hero)
