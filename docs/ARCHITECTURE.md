# Architecture

GameBuddy itself is one Python process (PySide6) plus small system tools. Optional game
control uses the external `ydotoold` service; the app exposes its local Unix socket from
that same process.

```
src/gamebuddy/
├── cli.py            command line; talks to the running widget over IPC
├── config.py         TOML config (dataclasses, defaults, 0600 when a key is stored)
├── control.py        bounded ydotool input, guarded by Hyprland focus and window identity
├── i18n.py           all 50 Omarchy languages, from ~/.config/omarchy/language else the locale
├── ipc.py            Unix socket, newline JSON; single-instance lock; event broadcast
├── kin.py            orchestrator: system prompt, tool loop, history, pins, memory
├── prompts.py        Ask-mode and Coach-mode prompts
├── memory.py         SQLite: conversations, messages, memories, pin, coach_log
├── llm/              provider-neutral Message/ToolSpec; Anthropic + OpenAI-compatible backends
├── tools/            web search, pins, memory, plus the conditional game_action tool
├── capture/          hyprland (hyprctl+grim), sway (swaymsg+grim), wlroots (grim), x11, macos (dev)
├── audio/            Recorder (push-to-talk), HandsFreeListener (energy VAD), player
├── speech/           STT (openai, faster_whisper, whispercpp), TTS (openai, piper, espeak)
├── coach/            observer (dhash), gate (grounding checks), pipeline (loop + logging)
└── ui/               widget, picker, settings, onboarding, theme, bridge (Qt signals), app wiring
```

## Threads

- GUI thread: Qt widgets only.
- `QThreadPool` workers: capture → LLM call → tool execution → TTS. Results come back through
  `ui/bridge.py` signals (queued connections).
- `gamebuddy-ipc` thread: accepts socket connections; read-only requests (`ping`, `status`,
  `windows`) are answered in place, everything else is emitted as a `command` signal and
  executed on the GUI thread.
- Audio callbacks run on the PortAudio thread and only append to buffers / emit levels.
- `gamebuddy-coach` thread: the observation loop.

## Conversation history

History is stored provider-neutrally (`Message.to_record`). Assistant turns also keep the
provider's raw content blocks (`raw`), so Anthropic turns are replayed verbatim (thinking and
`tool_use` blocks intact). Tool results are grouped into one user message for Anthropic and
emitted as `role: tool` for OpenAI-compatible APIs. `recent_messages()` trims a dangling tool
call at the end of the window so a replay never starts with an orphan result.

## Capture

Hyprland resolves the selected client again by address and captures its current
`stableId` with `grim -T`; a missing target or capture identifier is an error, with no
desktop fallback. Other backends use their supported window/region capture APIs and mask
the widget where it may overlap. `capture.max_bytes` bounds encoded JPEG size. The short
in-memory reuse cache is scoped to the selected window identity and is bypassed for the
coach's stability re-capture. `gamebuddy capture` exercises one actual target; the coach's
blank-frame filter is only a uniform-image check, not proof that a live game is selected.

## Optional game input

Control starts disabled and is never persisted. The app enables it only after the user
confirms in the UI, with a selected window, Hyprland, screenshots enabled, a vision-capable
provider, and a working `ydotool` daemon with `/dev/uinput` access. Kin exposes `game_action`
only while that state is active and the current request has a screenshot. Each model call
may execute one short key pulse or one click; a fresh screenshot becomes the next decision's
input. This repeats for an explicit multi-step goal, up to 120 inputs or 15 minutes by
default. The UI toggle or `gamebuddy control off` stops further input. Before each input,
the controller rechecks the selected window identity and Hyprland's active window; it
refuses clicks covered by the GameBuddy overlay and always attempts to release the
key/button. Follow-up images are kept out of persistent conversation history. Changing or
losing the selected game disables control. This is a sequence of model requests, not a
constant-FPS video stream; provider latency sets the pace, so fast action games are outside
the intended use.

## Why Qt and not a Quickshell/QML panel

Quickshell would give a true layer-shell overlay and shares the OmaPiP toolchain, but the
audio, model and tool pipeline is Python. The split keeps the widget usable on any Wayland
compositor or X11; the IPC event stream (`{"cmd": "subscribe"}`) exists precisely so a QML
panel can be written later without touching the core.
