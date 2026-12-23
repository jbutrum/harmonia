import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from app.state import AppState, LyricReactiveSettings, ensure_default_presets, ensure_mythic_presets, load_preset


PRESETS_DIR = Path(__file__).resolve().parent.parent / "presets"
BUILTIN_PRESETS = (
    "preset_1.json",
    "preset_2.json",
    "preset_3.json",
    "preset_4.json",
    "stage_1_ismenia.json",
    "stage_2_sparti.json",
    "stage_3_concord.json",
    "stage_4_amphisbaena.json",
    "stage_5_elysium.json",
)


class BuiltinReactivePresetsTests(unittest.TestCase):
    def test_fresh_release_seeds_safe_reactive_blocks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            ensure_default_presets(path)
            ensure_mythic_presets(path)
            self.assertEqual({p.name for p in path.glob("*.json")}, set(BUILTIN_PRESETS))
            for name in BUILTIN_PRESETS:
                with self.subTest(preset=name):
                    payload = json.loads((path / name).read_text(encoding="utf-8"))
                    self.assertEqual(payload["lyrics"]["reactive"], asdict(LyricReactiveSettings()))

    def test_builtin_reactive_blocks_load_exactly(self):
        self.assertEqual(len(set(BUILTIN_PRESETS)), 9)
        defaults = asdict(LyricReactiveSettings())
        self.assertEqual(defaults["style"], "off")
        self.assertIs(defaults["hit_flash_enabled"], False)
        self.assertIs(defaults["auto_downgrade_low_res"], True)

        for name in BUILTIN_PRESETS:
            with self.subTest(preset=name):
                path = PRESETS_DIR / name
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
                reactive = payload["lyrics"]["reactive"]
                self.assertEqual(reactive, defaults)
                for key, value in defaults.items():
                    self.assertIs(type(reactive[key]), type(value), key)

                state = AppState()
                state.lyrics.reactive = LyricReactiveSettings(
                    style="vocal_halo", intensity_pct=44, driver="mid",
                    max_scale=1.3, max_shift_px=12, decay=0.4, deadzone=0.1,
                    hit_flash_enabled=True, auto_downgrade_low_res=False,
                )
                self.assertTrue(load_preset(state, path, apply_lyrics=True))
                self.assertEqual(asdict(state.lyrics.reactive), reactive)


if __name__ == "__main__":
    unittest.main()
