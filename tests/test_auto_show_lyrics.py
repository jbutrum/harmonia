import unittest

from app.state import LyricSettings, _strict_bool, clamp_lyric_settings


class AutoShowLyricsTests(unittest.TestCase):
    def test_default_is_false_and_malformed_values_are_false(self):
        self.assertFalse(LyricSettings().auto_show_when_present)
        for value in ({"x": 1}, ["x"], "false", "true", 1, 0, None):
            with self.subTest(value=value):
                ls = LyricSettings(auto_show_when_present=value)
                clamp_lyric_settings(ls)
                self.assertIs(ls.auto_show_when_present, False)

    def test_valid_bool_is_preserved(self):
        ls = LyricSettings(auto_show_when_present=True)
        clamp_lyric_settings(ls)
        self.assertIs(ls.auto_show_when_present, True)


if __name__ == "__main__":
    unittest.main()
