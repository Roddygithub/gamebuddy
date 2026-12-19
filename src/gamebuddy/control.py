"""Bounded game input for the explicitly enabled Hyprland control mode."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

from gamebuddy.capture.base import CaptureBackend, WindowInfo

MAX_KEY_PRESS_MS = 250
_KEYCODES = {
    "a": 30,
    "b": 48,
    "c": 46,
    "d": 32,
    "e": 18,
    "f": 33,
    "g": 34,
    "h": 35,
    "i": 23,
    "j": 36,
    "k": 37,
    "l": 38,
    "m": 50,
    "n": 49,
    "o": 24,
    "p": 25,
    "q": 16,
    "r": 19,
    "s": 31,
    "t": 20,
    "u": 22,
    "v": 47,
    "w": 17,
    "x": 45,
    "y": 21,
    "z": 44,
    "0": 11,
    "1": 2,
    "2": 3,
    "3": 4,
    "4": 5,
    "5": 6,
    "6": 7,
    "7": 8,
    "8": 9,
    "9": 10,
    "backspace": 14,
    "space": 57,
    "enter": 28,
    "escape": 1,
    "tab": 15,
    "caps_lock": 58,
    "shift": 42,
    "ctrl": 29,
    "alt": 56,
    "minus": 12,
    "equal": 13,
    "left_bracket": 26,
    "right_bracket": 27,
    "backslash": 43,
    "semicolon": 39,
    "apostrophe": 40,
    "grave": 41,
    "comma": 51,
    "period": 52,
    "slash": 53,
    "up": 103,
    "left": 105,
    "right": 106,
    "down": 108,
    "f1": 59,
    "f2": 60,
    "f3": 61,
    "f4": 62,
    "f5": 63,
    "f6": 64,
    "f7": 65,
    "f8": 66,
    "f9": 67,
    "f10": 68,
    "f11": 87,
    "f12": 88,
}
_BUTTONS = {"left": 0, "right": 1, "middle": 2}


class GameControlError(RuntimeError):
    """An input action was refused or its backend failed."""


class GameInputController:
    """Post short virtual input only to the selected, focused Hyprland window."""

    def check_ready(self, backend: CaptureBackend) -> None:
        if backend.name != "hyprland" or not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            raise GameControlError("Game control currently requires a Hyprland session.")
        if not shutil.which("hyprctl"):
            raise GameControlError("hyprctl is required for safe, game-window-relative control.")
        if not shutil.which("ydotool"):
            raise GameControlError(
                "ydotool is required. Install it and start ydotoold before enabling control."
            )
        if not Path("/dev/uinput").exists():
            raise GameControlError("Game control needs the /dev/uinput device for the ydotool service.")
        self._run(["ydotool", "debug"], timeout=1.5)

    def perform(
        self,
        action: dict[str, object],
        backend: CaptureBackend,
        selected: WindowInfo,
        enabled: Callable[[], bool],
    ) -> str:
        self.check_ready(backend)
        kind = action.get("kind")
        if kind == "press_key":
            key = action.get("key")
            if not isinstance(key, str) or key not in _KEYCODES:
                raise GameControlError("Unsupported game key.")
            duration = action.get("duration_ms", 100)
            if (
                isinstance(duration, bool)
                or not isinstance(duration, int)
                or not 20 <= duration <= MAX_KEY_PRESS_MS
            ):
                raise GameControlError(f"Key duration must be from 20 to {MAX_KEY_PRESS_MS} ms.")
            self._press_key(_KEYCODES[key], duration, backend, selected, enabled)
            return f"Game action completed: tapped {key!r} for {duration} ms; the key was released."

        if kind == "click":
            x, y = action.get("x_norm"), action.get("y_norm")
            button = action.get("button", "left")
            if not self._normalized_coordinate(x) or not self._normalized_coordinate(y):
                raise GameControlError("Click coordinates must be integers from 0 to 1000.")
            if not isinstance(button, str) or button not in _BUTTONS:
                raise GameControlError("Mouse button must be left, right or middle.")
            self._click(int(x), int(y), _BUTTONS[button], backend, selected, enabled)
            return f"Game action completed: {button} click at {int(x)},{int(y)} in the selected game window."

        raise GameControlError("Choose one supported game action: press_key or click.")

    @staticmethod
    def _normalized_coordinate(value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 1000

    def _press_key(
        self,
        keycode: int,
        duration_ms: int,
        backend: CaptureBackend,
        selected: WindowInfo,
        enabled: Callable[[], bool],
    ) -> None:
        self._assert_target(backend, selected, enabled)
        try:
            self._run(["ydotool", "key", f"{keycode}:1"])
            deadline = time.monotonic() + duration_ms / 1000
            while time.monotonic() < deadline:
                self._assert_target(backend, selected, enabled)
                time.sleep(min(0.025, max(0.0, deadline - time.monotonic())))
        finally:
            # Always send key-up, including when control is switched off mid-press.
            self._run(["ydotool", "key", f"{keycode}:0"])

    def _click(
        self,
        x_norm: int,
        y_norm: int,
        button: int,
        backend: CaptureBackend,
        selected: WindowInfo,
        enabled: Callable[[], bool],
    ) -> None:
        window = self._assert_target(backend, selected, enabled)
        if window.rect != selected.rect:
            raise GameControlError(
                "The game window moved or resized since its screenshot. Ask again for a fresh frame."
            )
        x = window.rect.x + round((window.rect.w - 1) * x_norm / 1000)
        y = window.rect.y + round((window.rect.h - 1) * y_norm / 1000)
        self._refuse_overlay_click(backend, window, x, y)
        self._run(["hyprctl", "dispatch", "movecursor", str(x), str(y)])
        # Moving the pointer can change focus on focus-follows-mouse setups.
        self._assert_target(backend, selected, enabled)
        down, up = 0x40 | button, 0x80 | button
        try:
            self._run(["ydotool", "click", f"0x{down:02x}"])
            time.sleep(0.04)
        finally:
            # Pair the button-up even if control is disabled during the click.
            self._run(["ydotool", "click", f"0x{up:02x}"])

    def _assert_target(
        self,
        backend: CaptureBackend,
        selected: WindowInfo,
        enabled: Callable[[], bool],
    ) -> WindowInfo:
        if not enabled():
            raise GameControlError("Game control was turned off.")
        try:
            current = backend.find_window(selected.id)
            proc = subprocess.run(
                ["hyprctl", "-j", "activewindow"], capture_output=True, text=True, timeout=1.5, check=False
            )
            active = json.loads(proc.stdout) if proc.returncode == 0 else {}
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            raise GameControlError(f"Could not verify the focused game window: {exc}") from exc
        if not current or (current.id, current.app_id, current.capture_id) != (
            selected.id,
            selected.app_id,
            selected.capture_id,
        ):
            raise GameControlError("The selected game window changed or closed. Control was stopped.")
        if str(active.get("address", "")) != current.id:
            raise GameControlError(
                "Focus the selected game window before asking Buddy to act. Control was stopped."
            )
        return current

    @staticmethod
    def _refuse_overlay_click(backend: CaptureBackend, selected: WindowInfo, x: int, y: int) -> None:
        try:
            overlays = backend.own_windows()
        except Exception as exc:  # noqa: BLE001 — no click when target geometry is uncertain
            raise GameControlError(
                f"Could not check whether the GameBuddy overlay covers that point: {exc}"
            ) from exc
        for overlay in overlays:
            if overlay.id == selected.id:
                continue
            rect = overlay.rect
            if rect.x <= x < rect.x + rect.w and rect.y <= y < rect.y + rect.h:
                raise GameControlError(
                    "That point is covered by the GameBuddy widget; choose another game point."
                )

    @staticmethod
    def _run(command: list[str], timeout: float = 2.0) -> None:
        try:
            proc = subprocess.run(
                command, capture_output=True, text=True, timeout=timeout, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GameControlError(f"{command[0]} could not send game input: {exc}") from exc
        if proc.returncode:
            detail = (proc.stderr or proc.stdout).strip()[:200]
            raise GameControlError(f"{command[0]} could not send game input: {detail or proc.returncode}")
