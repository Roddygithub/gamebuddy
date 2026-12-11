# Changelog

## 0.7.4 — 2026-12-11

- **Updates run from a fresh checkout of the verified commit**: a detached
  checkout keeps uncommitted working-tree changes, so the installer could
  otherwise execute bytes outside the authenticated commit. The verified object
  is materialized in a throwaway worktree, `install.sh` and its build inputs run
  from there, and the worktree is removed afterwards. The canonical checkout
  stays the fetch source for the next update.

## 0.7.3 — 2026-12-10

- **The bar's Start no longer kills a healthy session**: the engine is launched
  detached and only its readiness wait is bounded. Previously the GUI itself ran
  under a 15-second timeout, so a normal session ended mid-use.
- **Updates are bound to an immutable commit**: the release tag is peeled to its
  commit SHA at check time, that exact object is fetched and checked out, and the
  checkout is verified before `install.sh` runs. A moved or replaced tag can no
  longer swap the installed code.
- **The build enforces the dependency lock**: `install.sh` stops instead of
  resolving floating requirements when the interpreter does not match the lock,
  and installs the hashed `requirements-build.lock` before building with
  `--no-build-isolation`. `GAMEBUDDY_ALLOW_UNLOCKED=1` is the explicit opt-out.

## 0.7.2 — 2026-12-03

- **No image sources of any form**: reference-style model images (`![alt][ref]`
  with `[ref]: file:///dev/zero`) now lose their source like inline ones, and
  every document built from model markdown refuses to resolve a resource at
  all — whatever still slips through renders as its alt text, never as a read.
- **The capture confirmation stays text**: `gamebuddy capture` prints the
  window title through the same display filter as every other foreign string,
  so an OSC sequence inside a title cannot drive the terminal.

## 0.7.1 — 2026-11-22

- **No image sources in answers**: model markdown images are replaced by their alt
  text before Qt renders a bubble, so a reply can no longer make the widget read a
  local device (`file:///dev/zero`); pinned content and streaming take the same path.
- **A bounded paste in every field**: the editable STT-model box installs the bounded
  line edit, so its native Qt paste never retrieves a foreign offer whole.
- **Console output stays text**: `gamebuddy ask`, `gamebuddy windows` and
  `gamebuddy eval` strip terminal control sequences from model replies, window
  titles, dataset labels and provider errors at the display boundary, while the
  JSON report keeps the raw text for exact replay.
- **A coach that keeps up**: the observation loop is now fixed-rate, so a slow
  model call no longer delays every later look, and stability is confirmed by one
  re-capture at `coach.confirm_poll_s` instead of waiting a whole interval —
  an otherwise eligible advice can go out after that fresh frame confirms it.
- **Bounded, measurable captures**: `capture.max_bytes` caps each screenshot
  (quality steps down before the frame shrinks), `capture.reuse_ms` reuses a frame
  captured moments ago so a chat turn and a coach look do not pay for the same
  screenshot twice, and every coach turn logs `capture_ms` / `eval_ms` /
  `confirm_ms` / `frame_kib`.
- **A voice that starts at once**: replies are now spoken sentence by sentence
  (`speech.tts.split_sentences`) instead of after the full text is synthesized,
  and a new reply silences the previous one. `timings.synthesis_s` now measures
  time to the *first* spoken segment.
- **Coach mode is vision-only, and says so**: coaching a frame needs a model that can see
  it, so turning coach mode on with a text-only model now shows a clear message naming the
  model instead of running a coach that answers from the window title. `CoachPipeline.can_see()`
  enforces it inside the loop too (`pre_gate:no_vision`). Chat with text-only models is
  unchanged. OCR remains deferred until annotated captures show whether it helps.
- **Blank captures are skipped**: a uniform frame (black screen, failed capture)
  no longer costs a perception call — counted in `coach.blank_frames` and logged
  as `pre_gate:blank_frame`.
- **`docs/ROADMAP.md`**: latency and perception roadmap.

## 0.7.0 — 2026-11-11

- **Coach evals**: `gamebuddy eval <dataset>` measures the coach on annotated
  captures — perception, grounding, latency and the decision to stay silent —
  with pass@k / pass^k reliability metrics. Reports keep the raw reasoner
  answers and `--replay` re-grades them without a model call, so prompt and
  gate changes can be regression-checked for free. Two synthetic example cases
  ship under `evals/coach/`.
- **`coach.save_frames`**: opt-in; keeps every candidate frame under
  `~/.local/share/gamebuddy/coach_frames/<game>/` (last 200 per game, private
  data directory) so real sessions can be annotated into eval cases.

## 0.6.2 — 2026-11-10

- **Larger tray icon**: the symbolic icon now fills more of the canvas so it matches
  the size of other plugins' tray icons.

- **Tray icon now follows updates**: install/update refreshes the hicolor icon cache and
  restarts the Omarchy bar, so the system-tray icon no longer keeps a stale pixmap after an
  update.

## 0.6.0 — 2026-11-10

- **Buddy has a face that says "talk to me"**: a rounded blob wearing a headset, with pill eyes that
  blink and a mic that emits waves while you speak. Every colour comes from the active theme — body
  on the accent, headset on the secondary colour, eyes on the background — so the mascot changes
  with `omarchy theme set`, and the bar icon is redrawn to match in monochrome.
- **Bounded rendering**: model markdown is capped per answer, its links restricted to the web, the
  transcript keeps a bounded number of bubbles, and typed text and window titles are rendered as
  plain text instead of rich text.
- **Bounded helpers**: the bar's control script gives every engine call an absolute deadline and a
  capped answer, repeated bar clicks can no longer start the widget twice, and hands-free audio is
  admitted one utterance at a time instead of queueing threads.
- **Hash-pinned dependencies**: `requirements.lock` pins the production set with SHA-256 hashes for
  the supported target, and `install.sh` installs it with `--require-hashes`.
- **Bounded paste**: text fields truncate a paste instead of ingesting the whole clipboard.

## 0.5.0 — 2026-11-10

- **The overlay follows the Omarchy theme**: Buddy now reads the active theme's `colors.toml`
  (background, foreground, `accent`, and the ANSI red/green/grey slots) instead of the built-in
  palette, and repaints itself when `omarchy theme set` swaps themes — no restart. The unused
  `ui.theme` option is gone: following the desktop is the only behaviour.
- **All 50 Omarchy languages**: every language `omarchy language list` offers has a full UI
  translation, the language picker lists them by native name, `~/.config/omarchy/language` is
  honoured before the session locale, and Arabic, Hebrew, Persian and Urdu render right to left.

## 0.4.2 — 2026-11-10

- **`gamebuddy ask "…"` prints the answer**: the command waits for the reply on the same IPC
  connection and exits non-zero with the reason when the engine fails, so it composes in scripts
  and keybinds. `--no-wait` keeps the old fire-and-forget behaviour, and the IPC protocol gained
  the matching `{"cmd":"ask","wait":true}` request.
- **Engine errors follow the UI language**: missing Superwhisper, Codex login, voxtype and API-key
  messages are translated in all seven UI languages instead of always appearing in English.
- Refresh the marketplace preview and README screenshots from the current panel.

## 0.4.1 — 2026-11-10

- **The selected game window survives a restart**: GameBuddy remembers the window you chose and
  re-selects it on the next start when a window with the same application and title is open, or
  when that application has a single window. Ambiguous matches are left unselected rather than
  guessing, so a browser or a terminal is never captured by mistake.
- **Coach advice is confirmed before it is spoken**: a passing observation is now only a
  candidate, delivered once the next capture shows the same screen. A HUD flash or a transient
  tooltip no longer produces advice, at the cost of one interval of latency and no extra model
  call. `coach_log` records `pre_gate:await_stability` and `pre_gate:delivered`.

## 0.4.0 — 2026-11-10

- **Superwhisper as a speech-to-text engine**: choose `superwhisper` (or `stt = "superwhisper"`)
  and GameBuddy submits its own recording, then reads that session's transcript without pasting
  into the game. Processing mode, model, language and vocabulary follow Superwhisper's settings;
  microphone capture and shortcuts stay in GameBuddy, and the AI provider and reply voice remain
  configured here.
- **Reliable game-window capture**: the window picker selects the intended window, and Hyprland
  captures only that window through `grim -T` with its `stableId`, even on another workspace.
  A failed window capture no longer falls back to a desktop screenshot.
- **Sharper game vision by default**: `[capture] max_width = 2560` and `jpeg_quality = 90` keep
  small labels, portraits and numbers readable; existing configurations keep their saved values.
  The Dota Underlords instructions distinguish board, bench and shop.
- **Faster spoken replies**: a Piper voice installed in the engine's virtualenv is detected and
  used, the Python Piper voice is preloaded and reused in memory instead of reloading the model
  for each reply, and cached Whisper models are warmed in the background. `gamebuddy status`
  reports the last transcription, response and synthesis durations.
- Refresh the README guides and the current panel/compact-head/orb screenshots.
- Complete the Omarchy Quattro bar plugin with Buddy's themed head, explicit engine startup, AI settings and game-window controls.
- Use Buddy's head in the desktop application launcher as well as the tray.
- Add marketplace preview, dependency/setup/removal documentation and a submission draft.
- Back up compositor files changed by installation and remove owned includes during uninstall.
- Reuse existing virtualenvs during updates and constrain PyAV for local transcription compatibility.
- Store conversation history in a private data directory and protect existing SQLite database/sidecar files.
- Restrict fetched web pages and redirect targets to public IP addresses; pass local eSpeak text through stdin.
- Isolate Codex chats from user configuration and built-in tools; attach only the selected game capture.

## 0.3.1

- **GNOME and KDE Wayland get game vision**: new `portal` capture backend (whole screen) through `spectacle`, `gnome-screenshot` or the `org.freedesktop.portal.Screenshot` D-Bus portal (jeepney). Picked automatically from `XDG_CURRENT_DESKTOP`; `gamebuddy doctor` shows which backend is in use.
- **sway**: `gamebuddy sway-config` prints the `for_window` rule and push-to-talk/toggle `bindsym`s; `install.sh` writes and includes `~/.config/sway/gamebuddy.conf`.
- **Installer** handles apt, dnf and zypper besides pacman, and warns when `python3` is older than 3.11.
- **Ollama**: models without tool support no longer break a question (GameBuddy retries without tools); the suggested local model is now `qwen3-vl` (vision + tools).

## 0.3.0

- **Buddy has a face.** Vector avatar (no image assets) with four animated states: idle (blinks), listening (ring pulses with the mic level), thinking (orbiting dots), speaking (mouth moves). Colors follow the theme / Omarchy palette.
- **Orb mode is the new in-game default**: only the avatar and his last words (a caption that fades after a few seconds) stay on screen; clicks outside the orb reach the game. Click the avatar to open the full panel; pinned content opens it automatically; `ui.mode = "panel"` restores the old behaviour. `gamebuddy hyprland-config` sizes the window for the configured start mode.

## 0.2.1

- Self-update: `gamebuddy update` fetches the latest GitHub release tag into the install source and re-runs `install.sh`, then restarts the widget. A daily systemd user timer (`gamebuddy-update.timer`) checks for releases; `general.auto_update` = `notify` (default: bubble + tray action "Update to X") | `auto` (the timer installs it) | `off`.
- GitHub release workflow on `v*` tags (notes taken from this changelog).

## 0.2.0

- **Renamed GameBro → GameBuddy.** Package, CLI (`gamebuddy`), socket, config/data dirs, Hyprland class, systemd unit and Omarchy plugin id all follow. Existing `~/.config/gamebro` and `~/.local/share/gamebro` are moved automatically on first start; re-run `./install.sh` (it replaces the old `gamebro` symlink, desktop entry, service and Hyprland snippet).
- New STT engine `voxtype`: reuses Omarchy's dictation tool (`voxtype transcribe`), its model and GPU build. Picked automatically at onboarding when installed; `gamebuddy doctor` reports it.

## 0.1.1 — 2026-11-01

- `codex` provider: run on a ChatGPT Plus/Pro subscription through the OpenAI Codex CLI (no API key); actions envelope for pin/memory/search; friendly errors; `gamebuddy doctor` checks the CLI and login.
- Installer installs the offline speech extra (faster-whisper) by default.

## 0.1.0 — 2026-11-01

First public version.

- Qt widget: status, transcript, pinned panel, push-to-talk / hands-free mic button, compact mode.
- Providers: Anthropic (streaming, tools, vision), OpenAI-compatible (OpenAI, Ollama, LM Studio…).
- Tools: web search, page fetch, pin/unpin, remember/recall.
- Capture: Hyprland, sway, generic wlroots, X11, macOS (dev); overlay masking.
- Voice: OpenAI / faster-whisper / whisper.cpp STT; OpenAI / piper / espeak-ng TTS.
- Coach mode with structured-state gate and audit log.
- IPC socket + CLI; Hyprland config generator for three rule syntaxes; Omarchy bar widget;
  installer, desktop entry, systemd user service, PKGBUILD.
