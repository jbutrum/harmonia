"""Harmonia entry point, portable root path resolver, and 60 fps visualizer loop."""

from __future__ import annotations

from pathlib import Path
import sys
import time


def get_app_root() -> Path:
    """Resolve Harmonia's portable root directory (frozen exe or source layout)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_asset_path(filename: str) -> Path:
    """Resolve a bundled read-only asset (works in PyInstaller _MEIPASS and source layout)."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidate = Path(meipass) / "assets" / filename
            if candidate.exists():
                return candidate
    return get_app_root() / "assets" / filename


# Ensure `from app.<module> import ...` works when invoked as `python app\main.py`
if not getattr(sys, "frozen", False):
    _root_str = str(get_app_root())
    if _root_str not in sys.path:
        sys.path.insert(0, _root_str)

import ctypes  # noqa: E402
from ctypes import wintypes  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QAbstractNativeEventFilter, QEvent, QObject, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QAction, QFont, QGuiApplication, QIcon  # noqa: E402
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QMenu, QSystemTrayIcon  # noqa: E402

from app.assets import get_asset_loader  # noqa: E402
from app.audio_capture_portable import make_capture_engine  # noqa: E402
from app.audio_player import LocalAudioPlayer  # noqa: E402
from app.control_window import ControlWindow  # noqa: E402
from app.dsp import AudioRingBuffer, DspEngine, TestSignalGenerator  # noqa: E402
from app.library import MusicLibrary  # noqa: E402
from app.output_window import BlackCurtainWindow, OutputWindow, SimulatorWindow  # noqa: E402
from app.platform_paths import MAC_FONT_SUBSTITUTES, data_root, global_hotkeys_available  # noqa: E402
from app.state import (  # noqa: E402
    BG_MODES,
    VISUAL_MODES,
    ensure_default_presets,
    ensure_mythic_presets,
    ensure_preset_display_metadata,
    load_mythic_pack_manifest,
    load_settings,
    save_settings,
)


def _ensure_portable_dirs(app_root: Path) -> dict[str, Path]:
    dirs = {
        "config": app_root / "config",
        "presets": app_root / "presets",
        "playlists": app_root / "playlists",
        "media": app_root / "media",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


class ShortcutFilter(QObject):
    """Application-wide hotkey handler avoiding capture during text/spinbox entry."""

    def __init__(self, control: ControlWindow, quit_cb) -> None:
        super().__init__()
        self._control = control
        self._quit_cb = quit_cb

    def eventFilter(self, obj, event) -> bool:  # type: ignore[override]
        if event.type() != QEvent.Type.KeyPress:
            return False

        key = event.key()
        mods = event.modifiers()

        # Let Esc and any key inside an open modal dialog or popup menu/dropdown work normally
        if QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:
            return False

        if key == Qt.Key.Key_Escape:
            return False

        if key == Qt.Key.Key_Q and (mods & Qt.KeyboardModifier.ControlModifier):
            self._control.confirm_and_quit()
            return True

        if key == Qt.Key.Key_L and mods in (
            Qt.KeyboardModifier.AltModifier,
            Qt.KeyboardModifier.ControlModifier,
        ):
            self._control.toggle_classic_browser()
            return True

        focus = QApplication.focusWidget()
        browser = getattr(self._control, "_classic_browser", None)
        if browser is not None and focus is not None and focus.window() is browser:
            return False
        if isinstance(focus, (QLineEdit, QAbstractSpinBox)):
            return False

        if key == Qt.Key.Key_V and (mods & Qt.KeyboardModifier.ControlModifier):
            clip = QApplication.clipboard().text().strip()
            if clip and self._control.handle_paste_shortcut(clip):
                return True
            return False

        if key == Qt.Key.Key_Space:
            self._control.toggle_blackout()
            return True
        if key == Qt.Key.Key_F:
            self._control.toggle_freeze()
            return True
        if key == Qt.Key.Key_S:
            self._control.trigger_flash()
            return True
        if key == Qt.Key.Key_T:
            self._control.toggle_bg_transparent_black()
            return True
        if key == Qt.Key.Key_P:
            self._control.toggle_play_pause()
            return True
        if key == Qt.Key.Key_Left:
            if mods & Qt.KeyboardModifier.ShiftModifier:
                self._control.seek_relative(-10.0)
            else:
                self._control.prev_track()
            return True
        if key == Qt.Key.Key_Right:
            if mods & Qt.KeyboardModifier.ShiftModifier:
                self._control.seek_relative(10.0)
            else:
                self._control.next_track()
            return True
        if key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4):
            if mods & Qt.KeyboardModifier.AltModifier:
                self._control.activate_mythic_stage(key - Qt.Key.Key_0)
            else:
                self._control.recall_preset_slot(key - Qt.Key.Key_0)
            return True
        if key == Qt.Key.Key_5 and (mods & Qt.KeyboardModifier.AltModifier):
            self._control.activate_mythic_stage(5)
            return True
        if key == Qt.Key.Key_N:
            self._control.next_mythic_stage()
            return True
        if key == Qt.Key.Key_BracketLeft:
            self._control.step_visualizer_preset(-1)
            return True
        if key == Qt.Key.Key_BracketRight:
            self._control.step_visualizer_preset(1)
            return True
        if key == Qt.Key.Key_R:
            self._control.reset_vu_peak()
            return True

        return False


_WM_HOTKEY = 0x0312
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_NOREPEAT = 0x4000
_VK_H = 0x48
_VK_B = 0x42
_HOTKEY_RESCUE_CONSOLE = 1001
_HOTKEY_BLACKOUT = 1002


class WinGlobalHotkeyFilter(QAbstractNativeEventFilter):
    """System-wide Win32 rescue hotkeys (Ctrl+Shift+H console, Ctrl+Shift+B blackout)."""

    def __init__(self, on_rescue, on_blackout) -> None:
        super().__init__()
        self._on_rescue = on_rescue
        self._on_blackout = on_blackout
        self._registered: list[int] = []

    def register(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        mods = _MOD_CONTROL | _MOD_SHIFT | _MOD_NOREPEAT
        for hk_id, vk in ((_HOTKEY_RESCUE_CONSOLE, _VK_H), (_HOTKEY_BLACKOUT, _VK_B)):
            try:
                if user32.RegisterHotKey(None, hk_id, mods, vk):
                    self._registered.append(hk_id)
            except Exception:
                pass

    def unregister(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        for hk_id in self._registered:
            try:
                user32.UnregisterHotKey(None, hk_id)
            except Exception:
                pass
        self._registered.clear()

    def nativeEventFilter(self, eventType, message):  # type: ignore[override]
        if sys.platform == "win32" and eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == _WM_HOTKEY:
                    if msg.wParam == _HOTKEY_RESCUE_CONSOLE:
                        self._on_rescue()
                        return True, 0
                    if msg.wParam == _HOTKEY_BLACKOUT:
                        self._on_blackout()
                        return True, 0
            except Exception:
                pass
        return False, 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    smoke_test = "--smoke-test" in args

    app_root = get_app_root()
    user_root = data_root(app_root)
    dirs = _ensure_portable_dirs(user_root)
    settings_path = dirs["config"] / "settings.json"
    is_first_run = not settings_path.is_file()
    ensure_default_presets(dirs["presets"])
    ensure_mythic_presets(dirs["presets"])
    ensure_preset_display_metadata(dirs["presets"])

    asset_loader = get_asset_loader(app_root)
    mythic_pack = asset_loader.as_legacy_pack_dict()

    # Disable DPI rounding distortion before constructing QApplication
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Harmonia")
    if sys.platform == "darwin":
        for windows_font, mac_font in MAC_FONT_SUBSTITUTES.items():
            QFont.insertSubstitution(windows_font, mac_font)

    ico_path = asset_loader.ico_path() or get_asset_path("harmonia.ico")
    emblem_alpha = asset_loader.get_path("emblem", "alpha")
    logo_path = (
        emblem_alpha
        if (emblem_alpha is not None and emblem_alpha.exists())
        else get_asset_path("harmonia_logo.png")
    )
    app_icon = QIcon()
    if ico_path.exists():
        app_icon = QIcon(str(ico_path))
    if app_icon.isNull():
        app_icon = asset_loader.get_icon("emblem", "alpha")
    if app_icon.isNull() and logo_path.exists():
        app_icon = QIcon(str(logo_path))
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    state = load_settings(settings_path)
    library = MusicLibrary(user_root)
    ring_buffer = AudioRingBuffer(capacity=32768, default_sample_rate=48000)
    dsp = DspEngine(fft_size=4096, low_fft_size=16384, waveform_points=256, silence_timeout_sec=0.50)
    player = LocalAudioPlayer(ring_buffer=ring_buffer, sample_rate=48000, channels=2)
    player.set_volume(state.volume)
    player.set_pre_fader(state.pre_fader)
    player.set_output_device(state.playback_device_name)
    loopback = make_capture_engine(ring_buffer)

    output_window = OutputWindow(
        state,
        app_root=app_root,
        default_bg_path=get_asset_path("default_bg.png"),
        mythic_pack=mythic_pack,
        asset_loader=asset_loader,
    )
    output_window.set_ring_buffer(ring_buffer)
    black_curtain_window = BlackCurtainWindow()
    simulator_window = SimulatorWindow(output_window)

    shutting_down = {"done": False}
    tray_ref: dict[str, QSystemTrayIcon | None] = {"icon": None}
    hotkey_ref: dict[str, WinGlobalHotkeyFilter | None] = {"filter": None}

    def shutdown() -> None:
        if shutting_down["done"]:
            return
        shutting_down["done"] = True
        timer.stop()
        watchdog_timer.stop()
        if hotkey_ref["filter"] is not None:
            hotkey_ref["filter"].unregister()
        if tray_ref["icon"] is not None:
            tray_ref["icon"].hide()
        control_window.stop_background_workers()
        loopback.close()
        player.close()
        save_settings(state, settings_path)
        simulator_window.close()
        output_window.close()
        black_curtain_window.close()
        control_window._force_quit = True
        control_window.close()
        app.quit()

    control_window = ControlWindow(
        state=state,
        app_root=app_root,
        player=player,
        loopback=loopback,
        output_window=output_window,
        on_quit=shutdown,
        library=library,
        logo_path=logo_path if logo_path.exists() else None,
        black_curtain_window=black_curtain_window,
        simulator_window=simulator_window,
        mythic_pack=mythic_pack,
        asset_loader=asset_loader,
    )
    if not app_icon.isNull():
        control_window.setWindowIcon(app_icon)
        simulator_window.setWindowIcon(app_icon)

    output_window.set_control_window(control_window)

    def show_and_raise_console() -> None:
        control_window.hide_output_window()
        control_window.showNormal()
        control_window.raise_()
        control_window.activateWindow()

    shortcut_filter = ShortcutFilter(control_window, shutdown)
    app.installEventFilter(shortcut_filter)

    hotkey_filter = WinGlobalHotkeyFilter(
        show_and_raise_console,
        lambda: control_window.toggle_blackout(force_instant=True),
    )
    hotkey_ref["filter"] = hotkey_filter
    if not smoke_test:
        app.installNativeEventFilter(hotkey_filter)
        hotkey_filter.register()

    if not smoke_test and QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(app_icon, app)
        tray.setToolTip("Harmonia — Sound & Light Visualizer")
        tray_menu = QMenu()
        hotkeys = global_hotkeys_available()
        act_show = QAction("Show Console" + (" (Ctrl+Shift+H)" if hotkeys else ""), tray_menu)
        act_show.triggered.connect(show_and_raise_console)
        act_bo = QAction("Blackout Output" + (" (Ctrl+Shift+B)" if hotkeys else ""), tray_menu)
        act_bo.triggered.connect(control_window.toggle_blackout)
        act_reset = QAction("Reset Safe Output Window", tray_menu)
        act_reset.triggered.connect(control_window.reset_safe_output_window)
        act_hide_output = QAction("Hide Output", tray_menu)
        act_hide_output.triggered.connect(control_window.hide_output_window)
        act_wiz = QAction("Quick Setup Wizard...", tray_menu)
        act_wiz.triggered.connect(control_window.open_quick_setup_wizard)
        act_quit = QAction("Quit Harmonia", tray_menu)
        act_quit.triggered.connect(control_window.confirm_and_quit)
        tray_menu.addAction(act_show)
        tray_menu.addAction(act_bo)
        tray_menu.addAction(act_reset)
        tray_menu.addAction(act_hide_output)
        tray_menu.addAction(act_wiz)
        tray_menu.addSeparator()
        tray_menu.addAction(act_quit)
        tray.setContextMenu(tray_menu)
        tray.activated.connect(
            lambda reason: show_and_raise_console()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            else None
        )
        tray.show()
        tray_ref["icon"] = tray

    app.screenAdded.connect(control_window.on_screens_changed)
    app.screenRemoved.connect(control_window.on_screens_changed)
    for screen in app.screens():
        screen.geometryChanged.connect(control_window.on_screens_changed)

    output_window.show()
    control_window.show()

    if not smoke_test:
        control_window.start_startup_probe()
        if (is_first_run or "--wizard" in args) and "--no-wizard" not in args:
            QTimer.singleShot(250, control_window.open_quick_setup_wizard)

    # Start live audio capture automatically on launch when not in built-in player mode
    if state.input_mode != "local_player":
        if loopback.is_available():
            if not smoke_test:
                control_window.set_input_mode(state.input_mode, start_stream=True)
            else:
                # Smoke test: verify device enumeration and brief open/close cleanly
                _ = loopback.list_devices("pinned_loopback")
                _ = loopback.list_devices("line_in")
                if state.input_mode == "default_loopback":
                    ok, _msg = loopback.start("default_loopback")
                    if ok:
                        loopback.stop()
        else:
            state.input_mode = "local_player"
            state.audio_source = "local"
            control_window._sync_controls_from_state()
            control_window._apply_player_visibility()
            control_window._update_audio_source_ui()

    last_tick = {"t": time.monotonic()}
    test_gen = TestSignalGenerator(sample_rate=48000)
    was_testing = {"on": False}
    smoke_counter = {"n": 0}
    orig_mode = state.mode
    orig_bg_mode = state.bg_mode
    orig_eq_opacity = state.eq_opacity
    orig_click_through = state.click_through
    orig_blackout_hides_bg = state.blackout_hides_bg
    orig_align = state.align_grid
    orig_blackout = state.blackout
    orig_freeze = state.freeze

    def on_tick() -> None:
        now = time.monotonic()
        dt = max(0.001, min(0.1, now - last_tick["t"]))
        last_tick["t"] = now

        if state.flash > 0.0:
            state.flash = max(0.0, state.flash - dt * 5.0)

        if control_window.is_test_signal_active():
            if not was_testing["on"]:
                test_gen.reset()
                was_testing["on"] = True
            n_samp = max(256, int(round(48000 * dt)))
            sig = test_gen.generate(
                n_samp,
                mode=control_window.test_signal_mode(),
                min_hz=state.min_hz,
                max_hz=state.max_hz,
            )
            ring_buffer.write(sig, 48000, timestamp=now)
        elif was_testing["on"]:
            was_testing["on"] = False

        if player.consume_track_ended():
            control_window.on_track_ended()

        control_window.tick_stage_sequencer(now)
        dsp.update(ring_buffer, state, dt, now=now)
        snap, show_lyr = control_window.get_lyric_frame(now)
        output_window.update_lyric_frame(snap, show_lyr, now=now)
        output_window.update_frame(
            dsp.levels,
            dsp.peaks,
            dsp.bass_energy,
            dsp.waveform,
            band_energies=dsp.band_energies,
            beat_pulse=dsp.beat_pulse,
            peak_alpha=dsp.peak_alpha,
            peak_trails=dsp.peak_trails,
            audio_active=dsp.audio_active,
            raw_waveform=dsp.raw_waveform,
            smooth_waveform=dsp.smooth_waveform,
            levels_slow=dsp.levels_slow,
            overload_energy=dsp.overload_energy,
        )
        control_window.update_preview()
        control_window.update_live_meter()
        control_window.update_transport_ui()

        if smoke_test:
            n = smoke_counter["n"]
            smoke_counter["n"] = n + 1
            mode_count = len(VISUAL_MODES)
            bg_count = len(BG_MODES)
            if n < mode_count:
                state.mode = VISUAL_MODES[n]
            elif n < mode_count + bg_count:
                state.bg_mode = BG_MODES[n - mode_count]
                state.eq_opacity = 0.65
            elif n == mode_count + bg_count:
                state.bg_mode = "Transparent"
                state.align_grid = True
            elif n == mode_count + bg_count + 1:
                state.align_grid = False
                state.blackout = True
                state.blackout_hides_bg = False
            elif n == mode_count + bg_count + 2:
                state.blackout_hides_bg = True
            elif n == mode_count + bg_count + 3:
                state.blackout = False
                state.freeze = True
                output_window.set_click_through(not state.click_through)
            elif n == mode_count + bg_count + 4:
                state.freeze = False
                state.flash = 0.8
            elif n >= mode_count + bg_count + 6:
                state.mode = orig_mode
                state.bg_mode = orig_bg_mode
                state.eq_opacity = orig_eq_opacity
                state.blackout_hides_bg = orig_blackout_hides_bg
                output_window.set_click_through(orig_click_through)
                state.align_grid = orig_align
                state.blackout = orig_blackout
                state.freeze = orig_freeze
                state.flash = 0.0
                shutdown()

    timer = QTimer()
    timer.setInterval(16)
    timer.timeout.connect(on_tick)
    timer.start()

    watchdog_timer = QTimer()
    watchdog_timer.setInterval(1500)
    watchdog_timer.timeout.connect(control_window.on_audio_watchdog)
    if not smoke_test:
        watchdog_timer.start()

    app.aboutToQuit.connect(shutdown)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
