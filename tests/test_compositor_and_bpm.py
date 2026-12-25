from __future__ import annotations

import unittest

import numpy as np
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from app.bpm import BpmClock
from app.command_bus import CommandBus
from app.compositor import (
    EFFECT_CATALOG,
    ClipSlot,
    CompositorEngine,
    CompositorState,
    EffectNode,
    MaskConfig,
    apply_effects,
    apply_mask,
)
from app.state import AppState
from visualizers.analyzer import AudioFrame


class TestBpmAndCommandBus(unittest.TestCase):
    def test_bpm_tap_and_multipliers(self) -> None:
        clk = BpmClock(120.0)
        clk.tap(10.0)
        bpm = clk.tap(10.5)
        self.assertAlmostEqual(bpm, 120.0, delta=0.5)
        self.assertAlmostEqual(clk.half_time(), 60.0, delta=0.1)
        self.assertAlmostEqual(clk.double_time(), 120.0, delta=0.1)
        snap = clk.tick(0.20, beat_energy=0.0, now=11.0)
        self.assertAlmostEqual(snap.beat_phase, 0.4, delta=0.01)
        clk.resync()
        self.assertEqual(clk.snapshot().beat_phase, 0.0)

    def test_command_bus_dispatch_and_subscribe(self) -> None:
        bus = CommandBus()
        seen: list[tuple[str, object]] = []
        bus.register("column.trigger", lambda v: f"col:{v}")
        bus.subscribe(lambda a, v: seen.append((a, v)))
        self.assertEqual(bus.dispatch("column.trigger", 3), "col:3")
        self.assertEqual(seen, [("column.trigger", 3)])
        self.assertIn("column.trigger", bus.list_actions())


class TestCompositorEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_column_trigger_crossfader_and_solo(self) -> None:
        st = CompositorState()
        triggered = st.trigger_column(0)
        self.assertGreaterEqual(triggered, 2)
        self.assertTrue(st.enabled)
        self.assertTrue(st.has_active_clips())

        eng = CompositorEngine(st)
        st.layers[0].bus = "A"
        st.layers[1].bus = "B"
        st.crossfader = 0.0  # Bus A full, Bus B silent
        self.assertEqual(eng._crossfade_gain("A"), 1.0)
        self.assertEqual(eng._crossfade_gain("B"), 0.0)

        app_state = AppState()
        frame = AudioFrame(
            spectrum=np.full(64, 0.6, dtype=np.float32),
            peaks=np.full(64, 0.7, dtype=np.float32),
            waveform=np.zeros(256, dtype=np.float32),
            raw_waveform=np.zeros(256, dtype=np.float32),
            smooth_waveform=np.zeros(256, dtype=np.float32),
            bands={"sub": 0.7, "bass": 0.8, "mid": 0.5, "high": 0.3},
        )
        bpm = BpmClock(120.0).snapshot()
        out = eng.composite(160, 90, frame, bpm, app_state)
        self.assertIsNotNone(out)
        self.assertEqual(out.width(), 160)
        self.assertEqual(out.height(), 90)

        st.clear_layer(0)
        st.clear_layer(1)
        self.assertFalse(st.has_active_clips())

    def test_all_effects_and_masks(self) -> None:
        img = QImage(64, 48, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(200, 100, 50, 255))
        bpm = BpmClock(120.0).snapshot()
        frame = AudioFrame(
            spectrum=np.zeros(64, dtype=np.float32),
            peaks=np.zeros(64, dtype=np.float32),
            waveform=np.zeros(256, dtype=np.float32),
            raw_waveform=np.zeros(256, dtype=np.float32),
            smooth_waveform=np.zeros(256, dtype=np.float32),
            bands={"sub": 0.5, "bass": 0.9, "mid": 0.4, "high": 0.2},
        )
        nodes = [EffectNode(effect_id=eid, enabled=True, amount=0.6, bind_source="bass", bind_amount=0.4) for eid, _ in EFFECT_CATALOG]
        fx_img = apply_effects(img, nodes, frame, bpm)
        self.assertEqual(fx_img.size(), img.size())

        masked_circle = apply_mask(fx_img, MaskConfig(shape="circle", feather=0.25, size=0.8))
        self.assertEqual(masked_circle.pixelColor(0, 0).alpha(), 0)
        masked_rect = apply_mask(fx_img, MaskConfig(shape="rect", feather=0.2, size=0.5, invert=True))
        self.assertEqual(masked_rect.pixelColor(32, 24).alpha(), 0)


if __name__ == "__main__":
    unittest.main()
