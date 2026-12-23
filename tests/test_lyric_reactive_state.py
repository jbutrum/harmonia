import json
import unittest
from dataclasses import asdict
from unittest.mock import MagicMock

from app.state import (
    AppState,
    LYRIC_REACTIVE_DRIVERS,
    LYRIC_REACTIVE_STYLES,
    LyricReactiveSettings,
    clamp_lyric_reactive_settings,
    load_preset,
    load_settings,
    save_preset,
    save_settings,
)


def memory_path(data=None):
    path = MagicMock()
    path.stem = "look"
    path.is_file.return_value = data is not None
    path.read_text.return_value = json.dumps(data)
    return path


def written(path):
    return json.loads(path.write_text.call_args.args[0])


class LyricReactiveStateTests(unittest.TestCase):
    def test_defaults_are_independent_and_off(self):
        first, second = AppState(), AppState()
        self.assertEqual(asdict(first.lyrics.reactive), {
            "style": "off", "intensity_pct": 65, "driver": "auto",
            "max_scale": 1.10, "max_shift_px": 6, "decay": 0.18,
            "deadzone": 0.03, "hit_flash_enabled": False,
            "auto_downgrade_low_res": True,
        })
        first.lyrics.reactive.style = "bass_breath"
        self.assertEqual(second.lyrics.reactive.style, "off")

    def test_all_supported_styles_and_drivers(self):
        for style in LYRIC_REACTIVE_STYLES:
            for driver in LYRIC_REACTIVE_DRIVERS:
                reactive = clamp_lyric_reactive_settings(
                    LyricReactiveSettings(style=style, driver=driver)
                )
                self.assertEqual((reactive.style, reactive.driver), (style, driver))

    def test_clamping_and_invalid_values(self):
        reactive = LyricReactiveSettings(
            style="unknown", driver="unknown", intensity_pct=101,
            max_scale=0.1, max_shift_px=-10, decay=4, deadzone=-1,
        )
        clamp_lyric_reactive_settings(reactive)
        self.assertEqual(
            (reactive.style, reactive.driver, reactive.intensity_pct,
             reactive.max_scale, reactive.max_shift_px, reactive.decay, reactive.deadzone),
            ("off", "auto", 100, 1.0, 0, 1.0, 0.0),
        )
        reactive.intensity_pct = -1
        reactive.max_scale = 3
        reactive.max_shift_px = 999
        reactive.decay = float("nan")
        reactive.deadzone = float("inf")
        clamp_lyric_reactive_settings(reactive)
        self.assertEqual(
            (reactive.intensity_pct, reactive.max_scale, reactive.max_shift_px,
             reactive.decay, reactive.deadzone),
            (0, 2.0, 100, 0.18, 0.03),
        )

    def test_settings_round_trip_and_old_settings(self):
        state = AppState()
        state.lyrics.reactive = LyricReactiveSettings(
            style="vocal_halo", intensity_pct=44, driver="mid", max_scale=1.3,
            max_shift_px=12, decay=0.4, deadzone=0.1,
            hit_flash_enabled=True, auto_downgrade_low_res=False,
        )
        path = memory_path()
        save_settings(state, path)
        loaded = load_settings(memory_path(written(path)))
        self.assertEqual(loaded.lyrics.reactive, state.lyrics.reactive)
        self.assertEqual(load_settings(memory_path({"lyrics": {}})).lyrics.reactive.style, "off")

    def test_malformed_nested_settings_are_safe(self):
        data = {"lyrics": {"reactive": {
            "style": "invalid", "driver": "invalid", "intensity_pct": "bad",
            "max_scale": "nan", "max_shift_px": None, "decay": "inf",
            "deadzone": -3, "hit_flash_enabled": "false",
            "auto_downgrade_low_res": "no", "unknown": 42,
        }}}
        reactive = load_settings(memory_path(data)).lyrics.reactive
        self.assertEqual(reactive.style, "off")
        self.assertEqual(reactive.driver, "auto")
        self.assertEqual((reactive.intensity_pct, reactive.max_scale, reactive.max_shift_px), (65, 1.1, 6))
        self.assertEqual((reactive.decay, reactive.deadzone), (0.18, 0.0))
        self.assertFalse(reactive.hit_flash_enabled)
        self.assertTrue(reactive.auto_downgrade_low_res)

    def test_strict_boolean_validation_for_settings_and_presets(self):
        invalid = ({"x": 1}, ["a"], "false", "true", 1, 0, None)
        for value in invalid + (True, False):
            with self.subTest(value=value):
                payload = {"lyrics": {"enabled": value, "reactive": {
                    "hit_flash_enabled": value, "auto_downgrade_low_res": value,
                }}}
                settings = load_settings(memory_path(payload))
                expected_flash = value if isinstance(value, bool) else False
                expected_downgrade = value if isinstance(value, bool) else True
                self.assertIs(settings.lyrics.enabled, expected_flash)
                self.assertIs(settings.lyrics.reactive.hit_flash_enabled, expected_flash)
                self.assertIs(settings.lyrics.reactive.auto_downgrade_low_res, expected_downgrade)
                target = AppState()
                self.assertTrue(load_preset(target, memory_path(payload), apply_lyrics=True))
                self.assertIs(target.lyrics.reactive.hit_flash_enabled, expected_flash)
                self.assertIs(target.lyrics.reactive.auto_downgrade_low_res, expected_downgrade)

    def test_strict_numeric_and_choice_validation_for_settings_and_presets(self):
        defaults = asdict(LyricReactiveSettings())
        numeric = ("intensity_pct", "max_scale", "max_shift_px", "decay", "deadzone")
        for value in (True, False, "high", "0.5", float("nan"), float("inf"), -float("inf"), None, {}):
            with self.subTest(value=value):
                raw = {key: value for key in numeric}
                raw.update(style=value, driver=value)
                payload = {"lyrics": {"reactive": raw}}
                settings = load_settings(memory_path(payload))
                target = AppState()
                self.assertTrue(load_preset(target, memory_path(payload), apply_lyrics=True))
                for reactive in (settings.lyrics.reactive, target.lyrics.reactive):
                    for key in numeric + ("style", "driver"):
                        self.assertEqual(getattr(reactive, key), defaults[key], key)

    def test_preset_write_gated_and_full_round_trip(self):
        state = AppState()
        state.lyrics.reactive = LyricReactiveSettings(
            style="transient_split", intensity_pct=88, driver="beat",
            max_scale=1.4, max_shift_px=15, decay=0.5, deadzone=0.2,
            hit_flash_enabled=True, auto_downgrade_low_res=False,
        )
        path = memory_path()
        save_preset(state, path)
        self.assertNotIn("reactive", written(path)["lyrics"])
        state.lyrics.apply_on_preset = True
        save_preset(state, path)
        payload = written(path)
        self.assertEqual(payload["lyrics"]["reactive"], asdict(state.lyrics.reactive))
        target = AppState()
        target.lyrics.enabled = True
        target.lyrics.sync_offset_ms = 123
        self.assertTrue(load_preset(target, memory_path(payload), apply_lyrics=True))
        self.assertEqual(target.lyrics.reactive, state.lyrics.reactive)
        self.assertTrue(target.lyrics.enabled)
        self.assertEqual(target.lyrics.sync_offset_ms, 123)

    def test_preset_opt_out_and_legacy_missing_reactive(self):
        state = AppState()
        state.lyrics.reactive.style = "bass_breath"
        payload = {"lyrics": {"reactive": {"style": "vocal_halo"}}}
        self.assertTrue(load_preset(state, memory_path(payload), apply_lyrics=False))
        self.assertEqual(state.lyrics.reactive.style, "bass_breath")
        for lyrics in (None, {}):
            state.lyrics.reactive.style = "bass_breath"
            self.assertTrue(load_preset(state, memory_path({"lyrics": lyrics}), apply_lyrics=True))
            self.assertEqual(state.lyrics.reactive.style, "bass_breath")
        for lyrics in ({"reactive": None}, {"reactive": {"driver": "beat"}}):
            state.lyrics.reactive.style = "bass_breath"
            self.assertTrue(load_preset(state, memory_path({"lyrics": lyrics}), apply_lyrics=True))
            self.assertEqual(state.lyrics.reactive.style, "off")

    def test_bad_preset_does_not_change_reactive(self):
        state = AppState()
        state.lyrics.reactive.style = "bass_breath"
        self.assertFalse(load_preset(state, memory_path(), apply_lyrics=True))
        self.assertEqual(state.lyrics.reactive.style, "bass_breath")


if __name__ == "__main__":
    unittest.main()
