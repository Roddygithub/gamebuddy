"""The assistant orchestrator ("Buddy"): builds context, runs the tool loop, streams text.

UI-agnostic: it talks to the outside world through ``KinCallbacks``.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from gamebuddy.config import Config
from gamebuddy.i18n import Translator
from gamebuddy.llm import ChatTurn, LLMProvider, Message, image_part, make_provider
from gamebuddy.memory import Store
from gamebuddy.prompts import ask_system_prompt
from gamebuddy.tools import ToolContext, build_tools
from gamebuddy.tools.registry import run_tool

log = logging.getLogger(__name__)


@dataclass
class KinCallbacks:
    on_status: Callable[[str], None] = lambda key: None  # i18n key: thinking | searching | speaking | ready
    on_text_delta: Callable[[str], None] = lambda text: None
    on_reply_done: Callable[[str], None] = lambda text: None
    on_pin: Callable[[str, str, str], None] = lambda title, md, kind: None
    on_unpin: Callable[[], None] = lambda: None
    on_memory: Callable[[str], None] = lambda note: None
    on_error: Callable[[str], None] = lambda message: None
    on_tool: Callable[[str, dict], None] = lambda name, args: None
    on_game_action: Callable[[dict, Callable[[], bool]], str] = (
        lambda _args, _session_current: "Game control is unavailable."
    )
    capture_fresh: Callable[[], bytes | None] = lambda: None
    control_enabled: Callable[[], bool] = lambda: False
    control_generation: Callable[[], int] = lambda: 0
    disable_control: Callable[[str], None] = lambda _reason: None
    extra: dict = field(default_factory=dict)


class Kin:
    def __init__(
        self, cfg: Config, store: Store, callbacks: KinCallbacks, provider: LLMProvider | None = None
    ):
        self.cfg = cfg
        self.store = store
        self.cb = callbacks
        self._provider = provider
        self._lock = threading.Lock()
        self.game_title = ""
        self.language = "en"
        self.busy = False
        self.autoplay_active = False
        self.last_error = ""  # why the last exchange produced no reply

    # ---- provider --------------------------------------------------------
    @property
    def provider(self) -> LLMProvider:
        if self._provider is None:
            self._provider = make_provider(self.cfg)
        return self._provider

    def reset_provider(self) -> None:
        self._provider = None

    # ---- main entry ------------------------------------------------------
    def ask(self, text: str, screenshot: bytes | None = None, media_type: str = "image/jpeg") -> str:
        """Run one exchange. Blocking; call from a worker thread."""
        if not text.strip():
            return ""
        with self._lock:
            self.busy = True
            self.autoplay_active = False
            self.last_error = ""
            try:
                return self._ask(text.strip(), screenshot, media_type)
            except Exception as exc:  # noqa: BLE001
                log.warning("ask failed: %s", exc)
                self.last_error = str(exc)
                self.cb.on_error(str(exc))
                return ""
            finally:
                self.busy = False
                self.autoplay_active = False
                self.cb.on_status("ready")

    def _ask(self, text: str, screenshot: bytes | None, media_type: str) -> str:
        self.cb.on_status("thinking")
        provider = self.provider
        control_generation = self.cb.control_generation()

        def control_session_current() -> bool:
            return self.cb.control_enabled() and self.cb.control_generation() == control_generation

        attach = bool(screenshot) and self.cfg.capture.attach_screenshot and provider.supports_vision()
        control_available = bool(
            attach and self.game_title and control_session_current() and self.cb.capture_fresh
        )
        ctx = ToolContext(
            pin=self._pin,
            unpin=self._unpin,
            remember=self._remember,
            recall=self.store.search_memories,
            status=self.cb.on_status,
            web_enabled=self.cfg.llm.web_search,
            current_game=self.game_title,
            game_action=(
                (lambda action: self.cb.on_game_action(action, control_session_current))
                if control_available
                else None
            ),
        )
        tools = build_tools(ctx)
        system = ask_system_prompt(
            name=self.cfg.general.assistant_name,
            language=self.language,
            personality=self.cfg.general.personality,
            game_title=self.game_title,
            memories=self.store.memories(limit=40, game=self.game_title),
            has_screenshot=attach,
            web_enabled=self.cfg.llm.web_search,
            control_enabled=control_available,
        )
        history = self.store.recent_messages(self.cfg.llm.history_messages)
        user_msg = Message(role="user", content=text)
        if attach and screenshot:
            user_msg.images = [image_part(screenshot, media_type)]
        self.store.add_message(user_msg)
        messages = history + [user_msg]

        final_text = ""
        final_actions = {
            "pin_content": "Pinned '",
            "unpin_content": "Pinned content removed.",
            "remember": "Saved to long-term memory.",
        }
        max_actions = self._positive_limit(
            self.cfg.game_control.max_actions_per_task, default=120, maximum=1000
        )
        max_duration_s = self._positive_limit(
            self.cfg.game_control.max_task_duration_s, default=900, maximum=7200
        )
        action_count = 0
        autonomous_started: float | None = None
        action_history: list[str] = []
        rounds_since_action = 0
        while rounds_since_action <= self.cfg.llm.max_tool_rounds:
            if autonomous_started is not None and not control_session_current():
                final_text = self._autoplay_message("autoplay_stopped", action_count)
                break
            turn: ChatTurn = provider.chat(
                system=system,
                messages=messages,
                tools=[
                    tool
                    for tool in tools
                    if tool.name != "game_action"
                    or rounds_since_action < self.cfg.llm.max_tool_rounds
                ],
                on_text=self.cb.on_text_delta,
                max_tokens=self.cfg.llm.max_tokens,
            )
            if autonomous_started is not None and not control_session_current():
                final_text = self._autoplay_message("autoplay_stopped", action_count)
                break
            if (
                autonomous_started is not None
                and turn.tool_calls
                and time.monotonic() - autonomous_started >= max_duration_s
            ):
                final_text = self._autoplay_message("autoplay_limit", action_count)
                break
            rounds_since_action += 1
            assistant = Message(
                role="assistant",
                content=turn.text,
                tool_calls=turn.tool_calls,
                raw=turn.raw,
                provider=provider.name,
            )
            messages.append(assistant)
            self.store.add_message(assistant)
            final_text = turn.text
            if not turn.tool_calls:
                break
            can_finish = bool(turn.text.strip())
            fresh_frame: bytes | None = None
            action_performed = False
            action_failed = False
            action_result = ""
            stop_requested = False
            for call in turn.tool_calls:
                self.cb.on_tool(call.name, call.arguments)
                if autonomous_started is not None and not control_session_current():
                    stop_requested = True
                if stop_requested or action_failed:
                    result = "Skipped because the autonomous game task has stopped."
                elif call.name == "game_action" and not control_session_current():
                    result = "Game control was turned off before this action."
                    stop_requested = True
                elif call.name == "game_action" and rounds_since_action > self.cfg.llm.max_tool_rounds:
                    result = "No game input is available for this model round."
                elif call.name == "game_action" and action_performed:
                    result = (
                        "Only one game input can be performed from each screenshot. "
                        "A new screenshot is required."
                    )
                else:
                    available_tools = [
                        tool
                        for tool in tools
                        if tool.name != "game_action"
                        or rounds_since_action <= self.cfg.llm.max_tool_rounds
                    ]
                    result = run_tool(available_tools, call.name, call.arguments)
                    if call.name == "game_action":
                        action_result = result
                        if result.startswith("Game action completed:"):
                            action_performed = True
                            action_count += 1
                            if autonomous_started is None:
                                autonomous_started = time.monotonic()
                                self.autoplay_active = True
                            if not control_session_current():
                                stop_requested = True
                            else:
                                fresh_frame = self.cb.capture_fresh()
                                if fresh_frame is None:
                                    reason = (
                                        "The action was sent, but GameBuddy could not capture the game "
                                        "afterward."
                                    )
                                    self.cb.disable_control(reason)
                                    action_failed = True
                                    action_result = reason
                                    result += " The follow-up capture failed; game control was turned off."
                                else:
                                    result += " A fresh game screenshot follows for the next decision."
                                    action_history.append(action_result)
                                    action_history = action_history[-6:]
                        else:
                            if not control_session_current() and "turned off" in result.lower():
                                stop_requested = True
                            else:
                                action_failed = True
                                self.cb.disable_control(result)
                can_finish = (
                    can_finish and call.name in final_actions and result.startswith(final_actions[call.name])
                )
                tool_msg = Message(role="tool", content=result, tool_call_id=call.id)
                messages.append(tool_msg)
                self.store.add_message(tool_msg)

            if action_failed:
                final_text = self._autoplay_message(
                    "autoplay_failed", action_count, reason=action_result or "game input failed"
                )
                break
            if stop_requested:
                final_text = self._autoplay_message("autoplay_stopped", action_count)
                break
            if action_performed:
                if not control_session_current():
                    final_text = self._autoplay_message("autoplay_stopped", action_count)
                    break
                if action_count >= max_actions or (
                    autonomous_started is not None
                    and time.monotonic() - autonomous_started >= max_duration_s
                ):
                    final_text = self._autoplay_message("autoplay_limit", action_count)
                    break
                if fresh_frame is None:
                    final_text = self._autoplay_message(
                        "autoplay_failed", action_count, reason="the next game screenshot was unavailable"
                    )
                    break
                # Each autonomous decision sees only the current frame and a short action trail.
                # Earlier frames stay out of both the model context and persistent conversation history.
                progress = "\n".join(f"- {item}" for item in action_history)
                messages = history + [
                    Message(
                        role="user",
                        content=(
                            f"Original objective: {text}\n\n"
                            f"Game inputs completed: {action_count}. Recent results:\n{progress}\n\n"
                            "Continue toward the objective using the current screenshot. "
                            "Make at most one input action, then wait for the next screenshot. "
                            "Stop and report when the objective is complete, clearly "
                            "failed, or cannot be pursued safely."
                        ),
                        images=[image_part(fresh_frame, media_type)],
                    )
                ]
                rounds_since_action = 0
                self.cb.on_status("thinking")
                continue
            if can_finish:
                break  # Successful local actions need no extra model round trip.
            self.cb.on_status("thinking")
        self.cb.on_reply_done(final_text)
        return final_text

    @staticmethod
    def _positive_limit(value: object, *, default: int, maximum: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return default
        return min(value, maximum)

    def _autoplay_message(self, key: str, actions: int, *, reason: str = "") -> str:
        return Translator(self.language)(key, actions=actions, reason=reason)

    # ---- tool callbacks --------------------------------------------------
    def _pin(self, title: str, markdown: str, kind: str) -> None:
        self.store.save_pin(title, markdown, kind)
        self.cb.on_pin(title, markdown, kind)

    def _unpin(self) -> None:
        self.store.clear_pin()
        self.cb.on_unpin()

    def _remember(self, note: str, game: str) -> None:
        self.store.remember(note, game)
        self.cb.on_memory(note)
