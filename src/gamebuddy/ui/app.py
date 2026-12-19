"""Application wiring: widget + Kin + audio + capture + coach + IPC + tray."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from typing import Any

from PySide6.QtCore import QFileSystemWatcher, QObject, Qt, QThreadPool, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QGuiApplication, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QMessageBox, QMenu, QSystemTrayIcon

from gamebuddy import APP_ID
from gamebuddy.capture import (
    CaptureBackend,
    CaptureError,
    Rect,
    WindowInfo,
    find_same_window,
    get_backend,
    load_remembered_window,
    remember_window,
    to_jpeg,
)
from gamebuddy.capture.base import overlay_mask
from gamebuddy.coach import CoachPipeline
from gamebuddy.coach.gate import Observation
from gamebuddy.config import Config, load_config, save_config
from gamebuddy.control import GameControlError, GameInputController
from gamebuddy.i18n import Translator, is_rtl
from gamebuddy.ipc import IPCServer
from gamebuddy.kin import Kin, KinCallbacks
from gamebuddy.llm import make_provider
from gamebuddy.llm.router import ProviderError, coach_model
from gamebuddy.memory import Store
from gamebuddy.ui.bridge import Bridge
from gamebuddy.ui.theme import (
    OMARCHY_CURRENT_DIR,
    THEME_GENERATION_FILE,
    omarchy_colors,
    ink_on,
    stylesheet,
    theme_file,
)
from gamebuddy.ui.widget import BuddyWidget

log = logging.getLogger(__name__)

# Engine error codes → i18n keys, so the friendly text follows the UI language.
_FRIENDLY = {
    "superwhisper_not_installed": "err_superwhisper_missing",
    "superwhisper_timeout": "err_superwhisper_timeout",
    "codex_not_installed": "err_codex_missing",
    "codex_not_logged_in": "err_codex_login",
    "codex_timeout": "err_codex_timeout",
    "voxtype_not_installed": "err_voxtype_missing",
    "voxtype_no_model": "err_voxtype_model",
    "voxtype_timeout": "err_voxtype_timeout",
    "missing_api_key": "err_missing_key",
}


def friendly_error(message: str, tr: Translator | None = None) -> str:
    translator = tr or Translator("en")
    for code, key in _FRIENDLY.items():
        if code in message:
            return translator(key)
    return message


class GameBuddyApp(QObject):
    def __init__(self, cfg: Config | None = None):
        super().__init__()
        self.cfg = cfg or load_config()
        self.tr = Translator(self.cfg.general.language)
        self.store = Store()
        self.bridge = Bridge()
        self.pool = QThreadPool.globalInstance()
        self.backend: CaptureBackend = get_backend(self.cfg.capture.backend)
        self.window: WindowInfo | None = None
        self.recorder = None
        self.listener = None
        self.coach: CoachPipeline | None = None
        self._coach_enabled = False
        self._coach_generation = 0
        self._coach_lock = threading.Lock()
        self._control_active = threading.Event()
        self._control_generation = 0
        self._control_lock = threading.Lock()
        self._game_input = GameInputController()
        self.ipc: IPCServer | None = None
        self.tray: QSystemTrayIcon | None = None
        self._speaking = threading.Event()
        self._timings: dict[str, float] = {}
        self._shot_lock = threading.Lock()
        self._capture_lock = threading.Lock()
        self._window_generation = 0
        self._capture_context = threading.local()
        self._shot: tuple[float, str, str, str, bytes] | None = None
        self._last_stt_text = ""
        self._speech_gen = 0  # bumped by each reply, so an older one stops talking
        self._speech_lock = threading.Lock()
        self._speech_cancelled: threading.Event | None = None
        self._speech_source = ""
        self._speech_capture_generation: int | None = None

        self.kin = Kin(self.cfg, self.store, self._kin_callbacks())
        self.kin.language = self.tr.language

        self.widget = BuddyWidget(
            self.tr,
            self.cfg.general.assistant_name,
            self.cfg.hotkeys.push_to_talk,
            self.cfg.ui.width,
            self.cfg.ui.height,
            mode=self.cfg.ui.mode,
            compact_orb=self.cfg.ui.compact_orb,
        )
        self.widget.ptt_mode = self.cfg.hotkeys.mode
        self._apply_theme()
        self._apply_direction()
        self._watch_theme()
        self._apply_window_flags()
        self._connect()

    # ---- setup ---------------------------------------------------------------
    def _apply_theme(self) -> None:
        # Always follow the desktop: the active Omarchy palette, DEFAULT without one.
        colors = omarchy_colors()
        app = QApplication.instance()
        if app:
            palette = QPalette()
            for role, value in (
                (QPalette.Window, colors["bg"]),
                (QPalette.WindowText, colors["text"]),
                (QPalette.Base, colors["panel2"]),
                (QPalette.AlternateBase, colors["panel"]),
                (QPalette.Text, colors["text"]),
                (QPalette.PlaceholderText, colors["text"]),
                (QPalette.Button, colors["panel2"]),
                (QPalette.ButtonText, colors["text"]),
                (QPalette.Highlight, colors["accent"]),
                (QPalette.HighlightedText, ink_on(colors["accent"])),
                (QPalette.ToolTipBase, colors["panel2"]),
                (QPalette.ToolTipText, colors["text"]),
            ):
                palette.setColor(role, QColor(value))
            palette.setColor(QPalette.Disabled, QPalette.Text, QColor(colors["muted"]))
            palette.setColor(QPalette.Disabled, QPalette.WindowText, QColor(colors["muted"]))
            palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(colors["muted"]))
            app.setPalette(palette)
            app.setStyleSheet(stylesheet(colors, self.cfg.ui.font_size, self.cfg.ui.opacity))
        self.widget.set_theme_colors(colors)

    def _apply_direction(self) -> None:
        """Arabic, Hebrew, Persian and Urdu read right to left; mirror the layout."""
        app = QApplication.instance()
        if app:
            app.setLayoutDirection(Qt.RightToLeft if is_rtl(self.tr.language) else Qt.LeftToRight)

    def _watch_theme(self) -> None:
        """Repaint when `omarchy theme set` swaps the palette, no restart needed."""
        self._theme_timer = QTimer(self)
        self._theme_timer.setSingleShot(True)
        self._theme_timer.setInterval(250)  # theme set writes several files in a row
        self._theme_timer.timeout.connect(self._on_theme_changed)
        self._theme_watcher = QFileSystemWatcher(self)
        for path in (
            str(OMARCHY_CURRENT_DIR),
            str(theme_file()),
            str(THEME_GENERATION_FILE),
        ):
            if Path(path).exists():
                self._theme_watcher.addPath(path)
        self._theme_watcher.directoryChanged.connect(lambda _p: self._theme_timer.start())
        self._theme_watcher.fileChanged.connect(lambda _p: self._theme_timer.start())

    def _on_theme_changed(self) -> None:
        # Omarchy replaces the theme directory and bumps theme.generation.
        # QFileSystemWatcher drops file watches when that directory is swapped.
        for path in (str(theme_file()), str(THEME_GENERATION_FILE)):
            if Path(path).is_file() and path not in self._theme_watcher.files():
                self._theme_watcher.addPath(path)
        self._apply_theme()

    def _apply_window_flags(self) -> None:
        flags = Qt.FramelessWindowHint | Qt.Window
        if self.cfg.ui.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.widget.setWindowFlags(flags)

    def _connect(self) -> None:
        w, b = self.widget, self.bridge
        b.stream_started.connect(w.begin_stream)
        w.send_text.connect(self.ask_text)
        w.ptt_pressed.connect(self.ptt_start)
        w.ptt_released.connect(self.ptt_stop)
        w.toggle_hands_free.connect(self.toggle_hands_free)
        w.toggle_coach.connect(self.toggle_coach)
        w.toggle_control.connect(self.toggle_control)
        w.pick_window.connect(self.pick_window)
        w.open_settings.connect(self.open_settings)
        w.unpin_requested.connect(self.unpin)
        w.quit_requested.connect(self.quit)
        w.hide_requested.connect(w.hide)
        w.new_conversation.connect(self.new_conversation)

        b.status.connect(w.set_status)
        b.user_text.connect(w.add_user)
        b.text_delta.connect(w.stream_delta)
        b.reply_done.connect(self._on_reply_done)
        b.tool.connect(lambda name: w.set_status("acting") if name == "game_action" else None)
        b.pin.connect(w.show_pin)
        b.unpin.connect(w.clear_pin)
        b.error.connect(self._on_error)
        b.update_available.connect(self._on_update_available)
        b.level.connect(w.set_level)
        b.coach_advice.connect(self._show_coach_advice)
        b.command.connect(self._handle_command_gui)
        b.window_lost.connect(self._on_window_lost)
        b.memory.connect(lambda _n: w.set_status("ready"))
        w.mode_changed.connect(self._on_mode_changed)

    def _kin_callbacks(self) -> KinCallbacks:
        b = self.bridge
        return KinCallbacks(
            on_status=b.status.emit,
            on_text_delta=b.text_delta.emit,
            on_reply_done=b.reply_done.emit,
            on_pin=b.pin.emit,
            on_unpin=b.unpin.emit,
            on_memory=b.memory.emit,
            on_error=b.error.emit,
            on_tool=lambda name, _args: b.tool.emit(name),
            on_game_action=self._perform_game_action,
            capture_fresh=lambda: self.capture_game(fresh=True),
            control_enabled=self._control_active.is_set,
            control_generation=self._get_control_generation,
            disable_control=self._disable_control_from_worker,
        )

    # ---- lifecycle -----------------------------------------------------------
    def start(self) -> None:
        self.ipc = IPCServer(self._handle_command_threadsafe)
        try:
            self.ipc.start()
        except RuntimeError as exc:
            log.error("%s", exc)
            raise
        self._restore_window()
        pin = self.store.load_pin()
        if pin:
            self.widget.show_pin(pin["title"], pin["markdown"], pin["kind"])
        for m in self.store.recent_messages(12):
            if m.role == "user" and m.content:
                self.widget.add_user(m.content)
            elif m.role == "assistant" and m.content:
                self.widget.add_bubble(m.content, "bro")
        if not self.store.recent_messages(1):
            self.widget.add_bubble(self.tr("welcome", name=self.cfg.general.assistant_name), "bro")
        self._setup_tray()
        if self.cfg.speech.tts == "piper":
            from gamebuddy.speech.tts import warm_piper_model

            self.pool.start(lambda: warm_piper_model(self.cfg))
        if self.cfg.speech.stt == "faster_whisper":
            from gamebuddy.speech.stt import warm_local_model

            self.pool.start(lambda: warm_local_model(self.cfg))
        if not self.cfg.ui.start_hidden:
            self.widget.show()
        if not self.cfg.general.onboarding_done:
            QTimer.singleShot(300, self.run_onboarding)
        if self.cfg.coach.enabled:
            QTimer.singleShot(1000, lambda: self.set_coach(True))
        self._update_info: dict | None = None
        if self.cfg.general.auto_update != "off" and not os.environ.get("GAMEBUDDY_NO_UPDATE_CHECK"):
            QTimer.singleShot(5000, self._check_update_async)

    def _on_mode_changed(self, mode: str) -> None:
        self.cfg.ui.mode = mode  # remembered across restarts (saved on quit / settings)

    # ---- updates -------------------------------------------------------------
    def _check_update_async(self) -> None:
        def work() -> None:
            try:
                from gamebuddy.update import check_for_update

                info = check_for_update()
            except Exception as exc:  # noqa: BLE001 — offline is fine
                log.debug("update check skipped: %s", exc)
                return
            if info.get("available"):
                self.bridge.update_available.emit(info)

        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _on_update_available(self, info: dict) -> None:
        self._update_info = info
        self.widget.add_bubble(self.tr("update_available", version=info["latest"]), "bro")
        if self.tray is not None and getattr(self, "_update_action", None) is not None:
            self._update_action.setVisible(True)
            self._update_action.setText(self.tr("update_now", version=info["latest"]))

    def update_now(self) -> None:
        import shutil
        import subprocess

        exe = shutil.which("gamebuddy") or sys.argv[0]
        self.widget.add_bubble(self.tr("update_started"), "bro")
        subprocess.Popen(
            [exe, "update"], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    def quit(self) -> None:
        self.set_hands_free(False)
        self.set_coach(False)
        self.set_control(False)
        if self.ipc:
            self.ipc.stop()
        save_config(self.cfg)
        self.store.close()
        app = QApplication.instance()
        if app:
            app.quit()

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        # Keep the symbolic name so the tray host can tint Buddy to its theme.
        assets = str(files("gamebuddy") / "assets")
        if assets not in QIcon.fallbackSearchPaths():
            QIcon.setFallbackSearchPaths([*QIcon.fallbackSearchPaths(), assets])
        icon = QIcon.fromTheme("gamebuddy-symbolic")
        self.tray = QSystemTrayIcon(icon, self)
        menu = QMenu()
        self._ai_menu = menu.addMenu("IA / raisonnement" if self.tr.language == "fr" else "AI / reasoning")
        menu.aboutToShow.connect(self._refresh_ai_menu)
        self._refresh_ai_menu()
        for label, slot in (
            (self.tr("show"), self.toggle_visible),
            (self.tr("pick_window"), self.pick_window),
            (self.tr("hands_free_on"), self.toggle_hands_free),
            (self.tr("coach_on"), self.toggle_coach),
            (self.tr("settings"), self.open_settings),
            (self.tr("quit"), self.quit),
        ):
            act = QAction(label, menu)
            act.triggered.connect(slot)
            menu.addAction(act)
        self._update_action = QAction(self.tr("update_now", version=""), menu)
        self._update_action.triggered.connect(self.update_now)
        self._update_action.setVisible(False)
        menu.insertAction(menu.actions()[-1], self._update_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_visible() if reason == QSystemTrayIcon.Trigger else None
        )
        self.tray.setToolTip(
            f"GameBuddy — {self.cfg.llm.provider} / {self.cfg.llm.model or 'default'} / {self.cfg.llm.effort}"
        )
        self.tray.show()

    def _refresh_ai_menu(self) -> None:
        from gamebuddy.llm.catalog import codex_models, reasoning_levels

        menu = self._ai_menu
        menu.clear()
        fr = self.tr.language == "fr"
        cfg = self.cfg.llm
        menu.setEnabled(not self.kin.busy)
        current = menu.addAction(f"{cfg.provider} / {cfg.model or 'default'} / {cfg.effort}")
        current.setEnabled(False)
        if cfg.provider == "codex":
            models = menu.addMenu("Modèle" if fr else "Model")
            group = QActionGroup(models)
            models.addAction(
                self._ai_choice(
                    "Défaut Codex" if fr else "Codex default",
                    not cfg.model,
                    lambda: self._choose_ai(model=""),
                    group,
                )
            )
            for item in codex_models():
                slug = item["slug"]
                models.addAction(
                    self._ai_choice(
                        item.get("display_name") or slug,
                        cfg.model == slug,
                        lambda _checked=False, m=slug: self._choose_ai(model=m),
                        group,
                    )
                )
        levels = reasoning_levels(cfg.provider, cfg.model)
        if levels:
            effort_menu = menu.addMenu("Raisonnement" if fr else "Reasoning")
            group = QActionGroup(effort_menu)
            for effort in levels:
                effort_menu.addAction(
                    self._ai_choice(
                        effort,
                        cfg.effort == effort,
                        lambda _checked=False, e=effort: self._choose_ai(effort=e),
                        group,
                    )
                )
        menu.addSeparator()
        menu.addAction("Autre IA / modèle…" if fr else "Other provider / model…", self.open_ai_settings)

    def _ai_choice(self, label, checked, slot, group):
        action = QAction(label, group)
        action.setCheckable(True)
        action.setChecked(checked)
        group.addAction(action)
        action.triggered.connect(slot)
        return action

    def _choose_ai(self, model: str | None = None, effort: str | None = None) -> None:
        from gamebuddy.llm.catalog import reasoning_levels

        if self.kin.busy:
            return
        cfg = self.cfg.llm
        if model is not None:
            cfg.model = model
            levels = reasoning_levels(cfg.provider, model)
            if levels and cfg.effort not in levels:
                cfg.effort = levels[0]
        if effort is not None:
            if effort not in reasoning_levels(cfg.provider, cfg.model):
                return
            cfg.effort = effort
        save_config(self.cfg)
        self.kin.reset_provider()
        if self.coach:
            self.coach._provider = None
        self._refresh_ai_menu()
        self.tray.setToolTip(f"GameBuddy — {cfg.provider} / {cfg.model or 'default'} / {cfg.effort}")

    def open_ai_settings(self) -> None:
        self.open_settings(ai_tab=True)

    # ---- window selection ----------------------------------------------------
    def pick_window(self) -> None:
        from gamebuddy.ui.picker import WindowPicker

        dlg = WindowPicker(self.backend, self.tr, APP_ID, self.widget)
        if dlg.exec() and dlg.selected:
            self.select_window(dlg.selected)

    def _restore_window(self) -> None:
        """Re-select the window chosen last session when it is still open."""
        app_id, title = load_remembered_window()
        if not app_id:
            return
        try:
            window = find_same_window(self.backend.list_windows(), app_id, title)
        except Exception as exc:  # noqa: BLE001 — a missing window list is not an error
            log.debug("window memory skipped: %s", exc)
            return
        if window:
            self.select_window(window)

    def select_window(self, window: WindowInfo | None) -> None:
        if self._control_active.is_set():
            self.set_control(False)
        with self._shot_lock:
            self.window = window
            self._window_generation += 1
            generation = self._window_generation
            self._shot = None
        # A Coach voice describes the old target and must stop with that target.
        # ASK replies are unrelated and remain audible.
        self._cancel_coach_speech(keep_capture_generation=generation)
        remember_window(window)
        self.kin.game_title = window.title if window else ""
        if self.coach:
            self.coach.game_title = self.kin.game_title
        self.widget.set_window_title(window.title if window else None)
        if self.ipc:
            self.ipc.broadcast("window", title=self.kin.game_title, id=window.id if window else "")

    def select_window_by_id(self, window_id: str) -> bool:
        w = self.backend.find_window(window_id)
        if w:
            self.select_window(w)
        return w is not None

    def _overlay_rect(self) -> Rect | None:
        # Direct Hyprland toplevel captures already exclude our separate window.
        if not self.cfg.capture.mask_overlay or self.backend.name == "hyprland":
            return None
        try:
            own = self.backend.own_windows(APP_ID)
        except Exception:  # noqa: BLE001
            own = []
        if own:
            return own[0].rect
        g = self.widget.frameGeometry()
        return Rect(g.x(), g.y(), g.width(), g.height()) if self.widget.isVisible() else None

    def capture_game(self, fresh: bool = False) -> bytes | None:
        """JPEG of the selected game window, or None. Safe to call from worker threads.

        A frame captured within ``capture.reuse_ms`` is reused, so a chat turn and a
        coach look do not each pay for the same screenshot. ``fresh=True`` bypasses
        the cache (the coach's stability check must look again).
        """
        with self._capture_lock:
            self._capture_context.generation = None
            return self._capture_game(fresh)

    def _capture_game(self, fresh: bool = False) -> bytes | None:
        with self._shot_lock:
            window = self.window
            if window is None:
                return None
            generation = self._window_generation
            source = (window.id, window.capture_id, window.app_id)
            cached = self._shot
            reuse = (
                not fresh
                and cached
                and cached[1:4] == source
                and (time.monotonic() - cached[0]) * 1000 < self.cfg.capture.reuse_ms
            )
        if reuse:
            lookup_failed = False
            try:
                current = self.backend.find_window(window.id)
            except Exception:  # noqa: BLE001 — stale frames fail closed
                current = None
                lookup_failed = True
            if current and (current.id, current.capture_id, current.app_id) == source:
                with self._shot_lock:
                    if (
                        self.window is window
                        and self._window_generation == generation
                        and self._shot is cached
                    ):
                        self._capture_context.generation = generation
                        return cached[4]
            with self._shot_lock:
                if self._shot is cached:
                    self._shot = None
            if not current or (current.id, current.capture_id, current.app_id) != source:
                if not lookup_failed:
                    self._notify_window_lost(window, generation)
                return None
        else:
            # Validate identity on fresh and expired-cache paths too. Backends
            # such as Hyprland may reuse a window address after replacement.
            lookup_failed = False
            try:
                current = self.backend.find_window(window.id)
            except Exception:  # noqa: BLE001 — stale frames fail closed
                current = None
                lookup_failed = True
            if not current or (current.id, current.capture_id, current.app_id) != source:
                with self._shot_lock:
                    if self._shot is cached:
                        self._shot = None
                if not lookup_failed:
                    self._notify_window_lost(window, generation)
                return None
        try:
            png = self.backend.capture(window)
        except CaptureError as exc:
            with self._shot_lock:
                if self.window is window:
                    self._shot = None
            if str(exc) in ("window_lost", "window_replaced"):
                self._notify_window_lost(window, generation)
            else:
                log.warning("capture failed: %s", exc)
            return None
        except Exception as exc:  # noqa: BLE001
            with self._shot_lock:
                if self.window is window:
                    self._shot = None
            log.warning("capture failed: %s", exc)
            return None
        mask = overlay_mask(window, self._overlay_rect())
        jpeg = to_jpeg(
            png,
            self.cfg.capture.max_width,
            self.cfg.capture.jpeg_quality,
            mask,
            self.cfg.capture.max_bytes,
        )
        with self._shot_lock:
            # A window can be changed while the backend is capturing it. Never
            # return or cache that old target after the user selects another.
            if self.window is not window or self._window_generation != generation:
                return None
            self._shot = (time.monotonic(), *source, jpeg)
            self._capture_context.generation = generation
        return jpeg

    def _notify_window_lost(self, window: WindowInfo, generation: int) -> None:
        with self._shot_lock:
            if self.window is not window or self._window_generation != generation:
                return
            self._shot = None
        self.bridge.window_lost.emit(window.id, window.capture_id, window.app_id, generation)

    def _capture_context_is_current(self, generation: int | None) -> bool:
        with self._shot_lock:
            return (
                generation is not None and generation == self._window_generation and self.window is not None
            )

    def _on_window_lost(self, window_id: str, capture_id: str, app_id: str, generation: int) -> None:
        with self._shot_lock:
            if (
                not self.window
                or self._window_generation != generation
                or (self.window.id, self.window.capture_id, self.window.app_id)
                != (window_id, capture_id, app_id)
            ):
                return
            self.window = None
            self._window_generation += 1
            generation = self._window_generation
            self._shot = None
        self.set_control(False)
        self._cancel_coach_speech(keep_capture_generation=generation)
        self.kin.game_title = ""
        self.widget.set_window_title(None)
        self.widget.add_error(self.tr("window_lost"))

    # ---- asking ------------------------------------------------------------
    def ask_text(self, text: str) -> None:
        text = text.strip()
        if not text or self.kin.busy:
            return
        self._cancel_speech()
        self.widget.add_user(text)
        self.widget.begin_stream()
        self.pool.start(lambda: self._ask_worker(text))

    def _ask_worker(self, text: str) -> None:
        try:
            shot = self.capture_game()
            started = time.monotonic()
            self.kin.ask(text, shot)
            self._timings["assistant_s"] = round(time.monotonic() - started, 2)
            log.info("assistant response: %.2fs", self._timings["assistant_s"])
        except ProviderError as exc:
            key = "error_no_key" if "missing_api_key" in str(exc) else "error_generic"
            self.bridge.error.emit(self.tr(key, error=str(exc)))
        except Exception as exc:  # noqa: BLE001
            self.bridge.error.emit(self.tr("error_generic", error=friendly_error(str(exc), self.tr)))

    def _on_reply_done(self, text: str) -> None:
        self.widget.end_stream(text)
        if text.strip() and self.cfg.speech.speak_replies and self.cfg.speech.tts != "none":
            self._queue_speech(text)

    def _queue_speech(
        self,
        text: str,
        *,
        coach_generation: int | None = None,
        capture_generation: int | None = None,
    ) -> None:
        """Assign cancellation before a worker can wait in the thread-pool queue."""
        from gamebuddy.audio import player

        with self._speech_lock:
            if coach_generation is not None:
                with self._coach_lock:
                    if not self._coach_enabled or coach_generation != self._coach_generation:
                        return
                if capture_generation is not None and not self._capture_context_is_current(
                    capture_generation
                ):
                    return
            if self._speech_cancelled:
                self._speech_cancelled.set()
            self._speech_gen += 1
            generation = self._speech_gen
            cancelled = threading.Event()
            self._speech_cancelled = cancelled
            self._speech_source = "coach" if coach_generation is not None else "reply"
            self._speech_capture_generation = capture_generation
            player.stop()
        self.pool.start(
            lambda: self._speak(text, generation, cancelled, coach_generation, capture_generation)
        )

    def _speak(
        self,
        text: str,
        generation: int,
        cancelled: threading.Event,
        coach_generation: int | None = None,
        capture_generation: int | None = None,
    ) -> None:
        """Synthesize sentence by sentence and stop promptly when superseded."""
        from gamebuddy.audio import player
        from gamebuddy.speech.tts import split_sentences, synthesize

        chunks = split_sentences(text)
        if not chunks:
            return

        def coach_current() -> bool:
            if coach_generation is None:
                return True
            with self._coach_lock:
                current = self._coach_enabled and coach_generation == self._coach_generation
            return current and (
                capture_generation is None or self._capture_context_is_current(capture_generation)
            )

        with self._speech_lock:
            if cancelled.is_set() or generation != self._speech_gen or not coach_current():
                return
            started = time.monotonic()
            self._speaking.set()
            if self.listener:
                self.listener.paused = True
        try:
            self.bridge.status.emit("speaking")
            for index, chunk in enumerate(chunks):
                if cancelled.is_set() or generation != self._speech_gen or not coach_current():
                    return
                audio, fmt = synthesize(chunk, self.cfg, self.tr.language)
                if index == 0:
                    self._timings["synthesis_s"] = round(time.monotonic() - started, 2)
                if cancelled.is_set() or generation != self._speech_gen or not coach_current():
                    return
                if audio:
                    player.play(audio, fmt, self.cfg.audio.output_device, cancelled)
        except Exception as exc:  # noqa: BLE001
            log.warning("tts failed: %s", exc)
        finally:
            with self._speech_lock:
                if generation == self._speech_gen:  # a newer reply owns the status now
                    self._speaking.clear()
                    self._speech_source = ""
                    self._speech_capture_generation = None
                    if self.listener:
                        self.listener.paused = False
                    self.bridge.status.emit("ready")

    def _cancel_speech(self) -> None:
        """Stop active playback and prevent its worker from voicing later chunks."""
        from gamebuddy.audio import player

        with self._speech_lock:
            self._speech_gen += 1
            if self._speech_cancelled:
                self._speech_cancelled.set()
            self._speech_source = ""
            self._speech_capture_generation = None
            player.stop()
            self._speaking.clear()
            if self.listener:
                self.listener.paused = False

    def _cancel_coach_speech(self, *, keep_capture_generation: int | None = None) -> None:
        """Stop stale Coach audio, preserving a job for a newly selected window."""
        from gamebuddy.audio import player

        with self._speech_lock:
            if self._speech_source != "coach":
                return
            if (
                keep_capture_generation is not None
                and getattr(self, "_speech_capture_generation", None) == keep_capture_generation
            ):
                return
            self._speech_gen += 1
            if self._speech_cancelled:
                self._speech_cancelled.set()
            self._speech_source = ""
            self._speech_capture_generation = None
            player.stop()
            self._speaking.clear()
            if self.listener:
                self.listener.paused = False

    def _on_error(self, message: str) -> None:
        self.widget.end_stream("")
        self.widget.add_error(friendly_error(message, self.tr))
        self.widget.set_status("ready")

    # ---- voice: push-to-talk -------------------------------------------------
    def ptt_start(self) -> None:
        if self.recorder and self.recorder.recording:
            return
        try:
            from gamebuddy.audio.recorder import Recorder

            if self.recorder is None:
                self.recorder = Recorder(
                    self.cfg.audio.sample_rate, self.cfg.audio.input_device, on_level=self.bridge.level.emit
                )
            self._cancel_speech()
            self.recorder.start()
            self.widget.set_recording(True)
            self.widget.set_status("listening")
            if self.ipc:
                self.ipc.broadcast("status", key="listening")
        except Exception as exc:  # noqa: BLE001
            self.widget.add_error(self.tr("error_mic", error=str(exc)))

    def ptt_stop(self) -> None:
        if not self.recorder or not self.recorder.recording:
            return
        wav = self.recorder.stop()
        self.widget.set_recording(False)
        if not wav:
            self.widget.set_status("ready")
            return
        self.widget.set_status("transcribing")
        self.pool.start(lambda: self._transcribe_and_ask(wav))

    def ptt_toggle(self) -> None:
        if self.recorder and self.recorder.recording:
            self.ptt_stop()
        else:
            self.ptt_start()

    def _transcribe_and_ask(self, wav: bytes) -> None:
        from gamebuddy.speech.stt import transcribe

        started = time.monotonic()
        try:
            text = transcribe(wav, self.cfg)
            self._timings["transcription_s"] = round(time.monotonic() - started, 2)
            log.info("voice transcription: %.2fs", self._timings["transcription_s"])
        except Exception as exc:  # noqa: BLE001
            self.bridge.error.emit(self.tr("error_stt", error=str(exc)))
            return
        if not text.strip():
            self.bridge.status.emit("ready")
            return
        self.bridge.user_text.emit(text)
        self.bridge.stream_started.emit()
        shot = self.capture_game()
        try:
            started = time.monotonic()
            self.kin.ask(text, shot)
            self._timings["assistant_s"] = round(time.monotonic() - started, 2)
            log.info("assistant response: %.2fs", self._timings["assistant_s"])
        except ProviderError as exc:
            key = "error_no_key" if "missing_api_key" in str(exc) else "error_generic"
            self.bridge.error.emit(self.tr(key, error=str(exc)))
        except Exception as exc:  # noqa: BLE001
            self.bridge.error.emit(self.tr("error_generic", error=friendly_error(str(exc), self.tr)))

    # ---- voice: hands-free ---------------------------------------------------
    def toggle_hands_free(self) -> None:
        self.set_hands_free(not (self.listener and self.listener.active))

    def set_hands_free(self, on: bool) -> None:
        if on:
            try:
                from gamebuddy.audio.recorder import HandsFreeListener

                if self.listener is None:
                    a = self.cfg.audio
                    self.listener = HandsFreeListener(
                        on_utterance=self._transcribe_and_ask,
                        sample_rate=a.sample_rate,
                        device=a.input_device,
                        threshold=a.vad_threshold,
                        silence_ms=a.vad_silence_ms,
                        max_utterance_s=a.vad_max_utterance_s,
                        idle_sleep_s=a.listening_idle_sleep_s,
                        on_level=self.bridge.level.emit,
                        on_sleep=lambda: self.bridge.command.emit({"cmd": "listen", "action": "off"}),
                    )
                self.listener.start()
            except Exception as exc:  # noqa: BLE001
                self.widget.add_error(self.tr("error_mic", error=str(exc)))
                return
        elif self.listener:
            self.listener.stop()
        self.widget.set_hands_free(on)
        self.widget.set_status("hands_free_on" if on else "ready")
        QTimer.singleShot(1500, lambda: self.widget.set_status("ready") if on else None)

    # ---- coach ---------------------------------------------------------------
    def toggle_coach(self) -> None:
        with self._coach_lock:
            enabled = self._coach_enabled
        self.set_coach(not enabled)

    # ---- game control -------------------------------------------------------
    def toggle_control(self) -> None:
        self.set_control(not self._control_active.is_set())

    def set_control(self, on: bool) -> None:
        if on:
            if self._control_active.is_set():
                self.widget.set_control(True)
                return
            if not self.widget.isVisible():
                self.widget.show()
                self.widget.raise_()
                self.widget.activateWindow()
            if self.window is None:
                self.widget.add_error(self.tr("control_needs_game"))
                self.widget.set_control(False)
                return
            try:
                self._game_input.check_ready(self.backend)
            except GameControlError as exc:
                self.widget.add_error(self.tr("control_unavailable", error=str(exc)))
                self.widget.set_control(False)
                return
            if not self.cfg.capture.attach_screenshot:
                self.widget.add_error(self.tr("control_needs_vision"))
                self.widget.set_control(False)
                return
            try:
                if not self.kin.provider.supports_vision():
                    self.widget.add_error(self.tr("control_needs_vision"))
                    self.widget.set_control(False)
                    return
            except Exception as exc:  # noqa: BLE001 — provider configuration can be incomplete
                self.widget.add_error(self.tr("control_unavailable", error=str(exc)))
                self.widget.set_control(False)
                return
            answer = QMessageBox.question(
                self.widget,
                self.tr("control_title"),
                self.tr("control_confirm"),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.widget.set_control(False)
                return
            with self._control_lock:
                self._control_generation += 1
                self._control_active.set()
            self.widget.set_control(True)
            self.widget.set_status("control_on")
            QTimer.singleShot(
                1800,
                lambda: self.widget.set_status("ready") if self._control_active.is_set() else None,
            )
            return

        with self._control_lock:
            was_active = self._control_active.is_set()
            self._control_active.clear()
            if was_active:
                self._control_generation += 1
        self.widget.set_control(False)
        if was_active:
            self.widget.set_status("control_off")
            QTimer.singleShot(
                1500,
                lambda: self.widget.set_status("ready") if not self._control_active.is_set() else None,
            )

    def _perform_game_action(
        self, action: dict[str, Any], session_current: Callable[[], bool]
    ) -> str:
        if not session_current():
            raise GameControlError("Game control was turned off.")
        selected = self.window
        if selected is None:
            raise GameControlError("No game window is selected.")
        try:
            return self._game_input.perform(
                action,
                self.backend,
                selected,
                lambda: self._control_active.is_set() and session_current(),
            )
        except Exception as exc:
            if session_current():
                self._disable_control_from_worker(str(exc))
            raise

    def _disable_control_from_worker(self, reason: str) -> None:
        with self._control_lock:
            was_active = self._control_active.is_set()
            self._control_active.clear()
            if was_active:
                self._control_generation += 1
        self.bridge.command.emit({"cmd": "control", "action": "off", "reason": reason})

    def _get_control_generation(self) -> int:
        with self._control_lock:
            return self._control_generation

    def set_coach(self, on: bool) -> None:
        if on:
            if self.coach is None:
                self.coach = CoachPipeline(
                    cfg=self.cfg,
                    store=self.store,
                    provider_factory=lambda: make_provider(self.cfg, coach_model(self.cfg)),
                    capture=self.capture_game,
                    capture_fresh=lambda: self.capture_game(fresh=True),
                    capture_context=lambda: getattr(self._capture_context, "generation", None),
                    context_is_current=self._capture_context_is_current,
                    on_advice=self._on_coach_advice,
                    language=self.tr.language,
                    game_title=self.kin.game_title,
                )
            try:  # a missing key surfaces on the first tick, as it always did
                ok, label = self.coach.can_see()
            except Exception:  # noqa: BLE001
                ok = True
            if not ok:
                # Better to refuse here than to run a coach that only reads the title.
                self.widget.add_error(self.tr("coach_needs_vision", model=label))
                return
            self.coach.start()
            with self._coach_lock:
                if not self._coach_enabled:
                    self._coach_generation += 1
                self._coach_enabled = True
        else:
            with self._coach_lock:
                if self._coach_enabled:
                    self._coach_generation += 1
                self._coach_enabled = False
            self._cancel_coach_speech()
            if self.coach:
                self.coach.stop()
        self.widget.set_coach(on)
        self.widget.set_status("coach_on" if on else "coach_off")
        QTimer.singleShot(1500, lambda: self.widget.set_status("ready"))

    def _on_coach_advice(self, obs: Observation, capture_generation: int | None = None) -> None:
        with self._coach_lock:
            generation = self._coach_generation
        if capture_generation is not None and not self._capture_context_is_current(capture_generation):
            return
        self.bridge.coach_advice.emit(obs.advice, obs.rationale, generation, capture_generation)
        if self.ipc:
            ipc = self.ipc

            def still_current() -> bool:
                with self._coach_lock:
                    coach_current = self._coach_enabled and generation == self._coach_generation
                return coach_current and (
                    capture_generation is None or self._capture_context_is_current(capture_generation)
                )

            def broadcast_if_current() -> None:
                ipc.broadcast("coach", should_send=still_current, advice=obs.advice)

            self.pool.start(broadcast_if_current)
        if self.cfg.coach.speak:
            self._queue_speech(
                obs.advice,
                coach_generation=generation,
                capture_generation=capture_generation,
            )

    def _show_coach_advice(
        self,
        advice: str,
        rationale: str,
        generation: int,
        capture_generation: int | None = None,
    ) -> None:
        with self._coach_lock:
            current = self._coach_enabled and generation == self._coach_generation
        if current and (capture_generation is None or self._capture_context_is_current(capture_generation)):
            self.widget.add_coach(advice, rationale)

    # ---- misc ----------------------------------------------------------------
    def unpin(self) -> None:
        self.store.clear_pin()
        self.widget.clear_pin()

    def new_conversation(self) -> None:
        self.store.new_conversation(self.kin.game_title)
        self.widget.clear_feed()

    def toggle_visible(self) -> None:
        if self.widget.isVisible():
            self.widget.hide()
        else:
            self.widget.show()
            self.widget.raise_()
            self.widget.activateWindow()

    def open_settings(self, ai_tab: bool = False) -> None:
        from gamebuddy.ui.settings import SettingsDialog

        dlg = (
            SettingsDialog(self.cfg, self.tr, self.widget, ai_tab=True)
            if ai_tab
            else SettingsDialog(self.cfg, self.tr, self.widget)
        )
        if dlg.exec():
            self.tr.set_language(self.cfg.general.language)
            self._apply_direction()
            self.kin.language = self.tr.language
            self.kin.reset_provider()
            if self.tray:
                self._refresh_ai_menu()
                cfg = self.cfg.llm
                self.tray.setToolTip(f"GameBuddy — {cfg.provider} / {cfg.model or 'default'} / {cfg.effort}")
            if self.coach:
                self.coach._provider = None
            hands_free = bool(self.listener and self.listener.active)
            if self.listener:
                self.listener.stop()
            self.listener = None
            if self.recorder:
                if self.recorder.recording:
                    self.recorder.stop()
                    self.widget.set_recording(False)
                self.recorder = None
            if hands_free:
                self.set_hands_free(True)
            self._apply_theme()
            self.widget.title.setText(self.cfg.general.assistant_name)
            if self.cfg.speech.stt == "faster_whisper":
                from gamebuddy.speech.stt import warm_local_model

                self.pool.start(lambda: warm_local_model(self.cfg))
            self.widget.ptt_key = self.cfg.hotkeys.push_to_talk
            self.widget.ptt_mode = self.cfg.hotkeys.mode
            self.widget.set_window_title(self.window.title if self.window else None)

    def run_onboarding(self) -> None:
        from gamebuddy.ui.onboarding import OnboardingWizard

        wiz = OnboardingWizard(self.cfg, self.tr, self.backend, self.widget)
        if wiz.exec():
            self.tr.set_language(self.cfg.general.language)
            self._apply_direction()
            self.kin.language = self.tr.language
            self.kin.reset_provider()
            self.widget.title.setText(self.cfg.general.assistant_name)
            if wiz.selected_window:
                self.select_window(wiz.selected_window)

    # ---- IPC -----------------------------------------------------------------
    def status_snapshot(self) -> dict[str, Any]:
        with self._coach_lock:
            coach_enabled = self._coach_enabled
        return {
            "ok": True,
            "visible": self.widget.isVisible(),
            "window": self.kin.game_title,
            "window_id": self.window.id if self.window else "",
            "recording": bool(self.recorder and self.recorder.recording),
            "hands_free": bool(self.listener and self.listener.active),
            "dropped_utterances": self.listener.dropped if self.listener else 0,
            "coach": coach_enabled,
            "control": self._control_active.is_set(),
            "autoplay": self.kin.autoplay_active,
            "coach_turn": dict(self.coach.metrics["last_turn"]) if self.coach else {},
            "busy": self.kin.busy,
            "backend": self.backend.name,
            "provider": self.cfg.llm.provider,
            "model": self.cfg.llm.model or "default",
            "effort": self.cfg.llm.effort,
            "talk_shortcut": self.cfg.hotkeys.push_to_talk,
            "talk_mode": self.cfg.hotkeys.mode,
            "timings": dict(self._timings),
            "language": self.tr.language,
        }

    def _handle_command_threadsafe(self, req: dict[str, Any]) -> dict[str, Any]:
        cmd = req.get("cmd")
        if cmd == "ping":
            return {"ok": True, "app": "gamebuddy"}
        if cmd == "status":
            return self.status_snapshot()
        if cmd == "windows":
            try:
                return {
                    "ok": True,
                    "windows": [w.__dict__ | {"rect": w.rect.__dict__} for w in self.backend.list_windows()],
                }
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}
        if cmd == "ask" and req.get("wait"):
            # Scriptable ask: answer on this connection instead of queueing to the UI.
            return self._ask_blocking(str(req.get("text", "")).strip())
        self.bridge.command.emit(req)
        return {"ok": True, "queued": cmd}

    def _ask_blocking(self, text: str) -> dict[str, Any]:
        """One exchange on the calling thread; returns the reply text or the error."""
        if not text:
            return {"ok": False, "error": "empty question"}
        if self.kin.busy:
            return {"ok": False, "error": "busy — another question is being answered"}
        self.bridge.user_text.emit(text)
        self.bridge.stream_started.emit()
        reply = self.kin.ask(text, self.capture_game())
        if reply.strip():
            return {"ok": True, "reply": reply}
        return {"ok": False, "error": friendly_error(self.kin.last_error or "no answer", self.tr)}

    def _handle_command_gui(self, req: dict[str, Any]) -> None:
        cmd, action = req.get("cmd"), req.get("action", "toggle")
        if cmd == "ptt":
            {"start": self.ptt_start, "stop": self.ptt_stop, "toggle": self.ptt_toggle}.get(
                action, self.ptt_toggle
            )()
        elif cmd == "ask":
            self.ask_text(str(req.get("text", "")))
        elif cmd == "toggle":
            self.toggle_visible()
        elif cmd == "show":
            self.widget.show()
            self.widget.raise_()
        elif cmd == "hide":
            self.widget.hide()
        elif cmd == "listen":
            self.set_hands_free(
                action == "on" if action in ("on", "off") else not (self.listener and self.listener.active)
            )
        elif cmd == "coach":
            self.set_coach(action == "on" if action in ("on", "off") else not self._coach_enabled)
        elif cmd == "control":
            self.set_control(action == "on" if action in ("on", "off") else not self._control_active.is_set())
            if action == "off" and req.get("reason"):
                self.widget.add_error(str(req["reason"]))
        elif cmd == "select_window":
            if not self.select_window_by_id(str(req.get("id", ""))):
                self.pick_window()
        elif cmd == "pick_window":
            self.pick_window()
        elif cmd == "unpin":
            self.unpin()
        elif cmd == "ai-settings":
            self.open_ai_settings()
        elif cmd == "settings":
            self.open_settings()
        elif cmd == "quit":
            self.quit()


def run_app(argv: list[str] | None = None) -> int:
    import sys

    QGuiApplication.setDesktopFileName(APP_ID)
    app = QApplication(argv or sys.argv)
    # Keep Qt's native controls on the same palette as our styled widgets.
    app.setStyle("Fusion")
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName("GameBuddy")
    app.setQuitOnLastWindowClosed(False)
    gb = GameBuddyApp()
    try:
        gb.start()
    except RuntimeError as exc:
        print(f"gamebuddy: {exc}", file=sys.stderr)
        return 2
    return app.exec()
