#!/usr/bin/env bash
# GameBuddy installer (user-level; root only for the distro package manager).
# Arch/Omarchy (pacman), Debian/Ubuntu (apt), Fedora (dnf), openSUSE (zypper); Hyprland and sway snippets.
#   ./install.sh            install or update
#   ./install.sh uninstall  remove what this script owns
set -euo pipefail

PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/gamebuddy"
VENV="$PREFIX/venv"
BIN="$HOME/.local/bin"
HYPR_DIR="$HOME/.config/hypr"
HYPR_SNIPPET="$HYPR_DIR/gamebuddy.conf"
SWAY_DIR="$HOME/.config/sway"
SWAY_SNIPPET="$SWAY_DIR/gamebuddy.conf"
TRAY_ICON="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/status/gamebuddy-symbolic.svg"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

say()  { printf '\033[1;35m[gamebuddy]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[gamebuddy]\033[0m %s\n' "$*" >&2; }
backup_file() { [ ! -f "$1" ] || cp -p -- "$1" "$1.bak.$(date +%Y%m%d-%H%M%S)"; }

uninstall() {
  say "removing venv, launcher, desktop entry and service"
  python3 - "$HYPR_DIR" "$SWAY_DIR" <<'PYREMOVE'
import shutil
import sys
import time
from pathlib import Path
hypr, sway = map(Path, sys.argv[1:])
for path, owned in (
    (hypr / "hyprland.conf", {f"source = {hypr / 'gamebuddy.conf'}"}),
    (hypr / "hyprland.lua", {'require("hypr.gamebuddy")', "require('hypr.gamebuddy')"}),
    (sway / "config", {f"include {sway / 'gamebuddy.conf'}"}),
):
    if not path.is_file():
        continue
    text = path.read_text()
    clean = "".join(line for line in text.splitlines(keepends=True) if line.strip() not in owned)
    if clean != text:
        shutil.copy2(path, f"{path}.bak.{time.strftime('%Y%m%d-%H%M%S')}")
        path.write_text(clean)
PYREMOVE
  systemctl --user disable --now gamebuddy.service gamebuddy-update.timer 2>/dev/null || true
  if [ -x "$BIN/gamebuddy" ]; then "$BIN/gamebuddy" quit >/dev/null 2>&1 || true; fi
  rm -rf "$VENV" "$BIN/gamebuddy" "$PREFIX/source_dir" "$TRAY_ICON" \
    "$HOME/.config/systemd/user/gamebuddy.service" \
    "$HOME/.config/systemd/user/gamebuddy-update.service" "$HOME/.config/systemd/user/gamebuddy-update.timer" \
    "${XDG_DATA_HOME:-$HOME/.local/share}/applications/gamebuddy.desktop"
  if [ -f "$HYPR_SNIPPET" ]; then
    rm -f "$HYPR_SNIPPET"
    say "removed GameBuddy Hyprland include"
  fi
  if [ -f "$HYPR_DIR/gamebuddy.lua" ]; then
    rm -f "$HYPR_DIR/gamebuddy.lua"
    say "removed GameBuddy Lua include"
  fi
  if [ -f "$SWAY_SNIPPET" ]; then
    rm -f "$SWAY_SNIPPET"
    say "removed GameBuddy sway include"
  fi
  say "kept your config (~/.config/gamebuddy) and database (~/.local/share/gamebuddy/gamebuddy.db)"
  exit 0
}
[ "${1:-}" = "uninstall" ] && uninstall

# ---- system packages -------------------------------------------------------
install_missing() {  # $1 = "check cmd" template with %s, $2 = install cmd, rest = packages
  local check="$1" inst="$2"; shift 2
  local missing=()
  for p in "$@"; do eval "${check//%s/$p}" >/dev/null 2>&1 || missing+=("$p"); done
  if [ ${#missing[@]} -gt 0 ]; then
    say "installing system packages: ${missing[*]} (sudo)"
    # shellcheck disable=SC2086
    sudo $inst "${missing[@]}"
  fi
}
if command -v pacman >/dev/null; then
  install_missing 'pacman -Qi %s' 'pacman -S --needed --noconfirm' python python-pip grim portaudio espeak-ng wl-clipboard
elif command -v apt-get >/dev/null; then
  install_missing 'dpkg -s %s' 'apt-get install -y' python3 python3-venv python3-pip grim libportaudio2 espeak-ng wl-clipboard
elif command -v dnf >/dev/null; then
  install_missing 'rpm -q %s' 'dnf install -y' python3 python3-pip grim portaudio espeak-ng wl-clipboard
elif command -v zypper >/dev/null; then
  install_missing 'rpm -q %s' 'zypper install -y' python3 python3-pip grim portaudio espeak-ng wl-clipboard
else
  warn "unknown package manager: install python>=3.11, grim, portaudio and espeak-ng yourself"
fi
PYV="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo 0)"
case "$PYV" in 3.1[1-9]|3.[2-9]*) ;; *) warn "python3 is $PYV; GameBuddy needs >= 3.11 (use pyenv/uv: uv python install 3.12)";; esac
case "${XDG_CURRENT_DESKTOP:-}" in
  *GNOME*|*KDE*) say "GNOME/KDE Wayland: game vision uses the whole screen via spectacle / gnome-screenshot / the xdg portal";;
esac

# ---- legacy GameBro (<= 0.1.1) ---------------------------------------------
LEGACY_PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}/gamebro"
if [ -d "$LEGACY_PREFIX" ] || [ -L "$BIN/gamebro" ]; then
  say "removing the old GameBro install (config and database are migrated on first start)"
  systemctl --user disable --now gamebro.service 2>/dev/null || true
  rm -f "$BIN/gamebro" "$HOME/.config/systemd/user/gamebro.service" \
    "${XDG_DATA_HOME:-$HOME/.local/share}/applications/gamebro.desktop" "$HYPR_DIR/gamebro.conf"
  rm -rf "$LEGACY_PREFIX/venv"
  if [ -f "$HYPR_DIR/hyprland.conf" ] && grep -q "gamebro.conf" "$HYPR_DIR/hyprland.conf"; then
    sed -i '/gamebro.conf/d; /# GameBro overlay rules and keybinds/d' "$HYPR_DIR/hyprland.conf"
  fi
fi

# ---- virtualenv ------------------------------------------------------------
mkdir -p "$PREFIX" "$BIN"
# requirements.lock pins every production dependency with its hashes for the
# supported target (Arch x86_64, Python $LOCK_PYTHON), and
# requirements-build.lock pins the build backend the same way. When the lock
# cannot be used we stop: resolving floating requirements at install time is
# exactly what the lock exists to prevent. GAMEBUDDY_ALLOW_UNLOCKED=1 is the
# deliberate, documented opt-out.
LOCK="$SRC_DIR/requirements.lock"
BUILD_LOCK="$SRC_DIR/requirements-build.lock"
LOCK_PYTHON=3.14
python_version=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if [ -f "$LOCK" ] && [ "$python_version" = "$LOCK_PYTHON" ]; then
  use_lock=yes
else
  use_lock=no
  if [ "${GAMEBUDDY_ALLOW_UNLOCKED:-0}" != "1" ]; then
    warn "requirements.lock targets Python $LOCK_PYTHON, but this interpreter is $python_version."
    warn "Refusing to install with floating (unhashed) requirements."
    warn "Use Python $LOCK_PYTHON (uv python install $LOCK_PYTHON) or set GAMEBUDDY_ALLOW_UNLOCKED=1 to opt out deliberately."
    exit 1
  fi
  warn "GAMEBUDDY_ALLOW_UNLOCKED=1: resolving from pyproject.toml without the lock"
fi
VENV_PYTHON="$python_version"
if [ "$use_lock" = yes ]; then VENV_PYTHON="$LOCK_PYTHON"; fi
# A venv can survive a system Python upgrade, so verify its interpreter too.
venv_python_version=""
if [ -x "$VENV/bin/python" ]; then
  venv_python_version=$("$VENV/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
fi
if [ "$venv_python_version" != "$VENV_PYTHON" ]; then
  if [ -e "$VENV" ]; then
    say "recreating venv with Python $VENV_PYTHON (found ${venv_python_version:-invalid environment})"
    rm -rf "$VENV"
  fi
fi
if command -v uv >/dev/null && uv --version >/dev/null 2>&1; then
  say "preparing venv with uv"
  if [ ! -x "$VENV/bin/python" ]; then uv venv --quiet --python "$VENV_PYTHON" "$VENV"; fi
  if [ "$use_lock" = yes ]; then
    uv pip install --quiet --python "$VENV/bin/python" --require-hashes -r "$LOCK"
    build_flags=()
    if [ -f "$BUILD_LOCK" ]; then
      uv pip install --quiet --python "$VENV/bin/python" --require-hashes -r "$BUILD_LOCK"
      build_flags+=(--no-build-isolation)
    fi
    uv pip install --quiet --python "$VENV/bin/python" --no-deps "${build_flags[@]}" "$SRC_DIR"
  else
    uv pip install --quiet --python "$VENV/bin/python" "$SRC_DIR[local]"
  fi
else
  say "creating venv with python -m venv"
  python3 -m venv "$VENV"
  if [ "$use_lock" = yes ]; then
    "$VENV/bin/pip" install --quiet --require-hashes -r "$LOCK"
    build_flags=()
    if [ -f "$BUILD_LOCK" ]; then
      "$VENV/bin/pip" install --quiet --require-hashes -r "$BUILD_LOCK"
      build_flags+=(--no-build-isolation)
    fi
    "$VENV/bin/pip" install --quiet --no-deps "${build_flags[@]}" "$SRC_DIR"
  else
    "$VENV/bin/pip" install --quiet --upgrade pip
    "$VENV/bin/pip" install --quiet "$SRC_DIR[local]"
  fi
fi
ln -sf "$VENV/bin/gamebuddy" "$BIN/gamebuddy"
case ":$PATH:" in *":$BIN:"*) ;; *) warn "add $BIN to your PATH";; esac

# ---- desktop entry + systemd user service ----------------------------------
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS" "$HOME/.config/systemd/user"
install -Dm644 "$SRC_DIR/src/gamebuddy/assets/gamebuddy-symbolic.svg" "$TRAY_ICON"
# Refresh the icon theme cache so hosts (quickshell/waybar) pick up the new
# symbolic icon instead of a stale cached pixmap, then restart the bar.
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" >/dev/null 2>&1 || true
command -v omarchy-restart-shell >/dev/null && omarchy-restart-shell >/dev/null 2>&1 || true
sed "s|@BIN@|$VENV/bin/gamebuddy|g" "$SRC_DIR/packaging/gamebuddy.desktop" > "$APPS/gamebuddy.desktop"
sed "s|@BIN@|$VENV/bin/gamebuddy|g" "$SRC_DIR/packaging/gamebuddy.service" > "$HOME/.config/systemd/user/gamebuddy.service"
sed "s|@BIN@|$VENV/bin/gamebuddy|g" "$SRC_DIR/packaging/gamebuddy-update.service" > "$HOME/.config/systemd/user/gamebuddy-update.service"
cp "$SRC_DIR/packaging/gamebuddy-update.timer" "$HOME/.config/systemd/user/gamebuddy-update.timer"
printf '%s\n' "$SRC_DIR" > "$PREFIX/source_dir"   # `gamebuddy update` pulls new tags here
systemctl --user daemon-reload 2>/dev/null || true
systemctl --user enable --now gamebuddy-update.timer 2>/dev/null || true

# ---- Hyprland rules + binds ------------------------------------------------
if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ] || [ -d "$HYPR_DIR" ]; then
  mkdir -p "$HYPR_DIR"
  if [ -f "$HYPR_DIR/hyprland.lua" ]; then
    HYPR_SNIPPET="$HYPR_DIR/gamebuddy.lua"
    backup_file "$HYPR_SNIPPET"
    "$VENV/bin/gamebuddy" hyprland-config --syntax lua > "$HYPR_SNIPPET"
    if ! grep -q 'hypr.gamebuddy' "$HYPR_DIR/hyprland.lua"; then
      backup_file "$HYPR_DIR/hyprland.lua"
      printf '\n-- GameBuddy overlay and shortcuts\nrequire("hypr.gamebuddy")\n' >> "$HYPR_DIR/hyprland.lua"
    fi
  else
    backup_file "$HYPR_SNIPPET"
    "$VENV/bin/gamebuddy" hyprland-config > "$HYPR_SNIPPET"
    MAIN="$HYPR_DIR/hyprland.conf"
    if [ -f "$MAIN" ] && ! grep -q "gamebuddy.conf" "$MAIN"; then
      backup_file "$MAIN"
      printf '\n# GameBuddy overlay rules and keybinds\nsource = %s\n' "$HYPR_SNIPPET" >> "$MAIN"
      say "added 'source = $HYPR_SNIPPET' to hyprland.conf"
    fi
  fi
  command -v hyprctl >/dev/null && hyprctl reload >/dev/null 2>&1 || true
fi

# ---- sway rule + binds -----------------------------------------------------
if [ -n "${SWAYSOCK:-}" ] || [ -f "$SWAY_DIR/config" ]; then
  mkdir -p "$SWAY_DIR"
  backup_file "$SWAY_SNIPPET"
  "$VENV/bin/gamebuddy" sway-config > "$SWAY_SNIPPET"
  if [ -f "$SWAY_DIR/config" ] && ! grep -q "gamebuddy.conf" "$SWAY_DIR/config"; then
    backup_file "$SWAY_DIR/config"
    printf '\n# GameBuddy overlay rule and keybinds\ninclude %s\n' "$SWAY_SNIPPET" >> "$SWAY_DIR/config"
    say "added 'include $SWAY_SNIPPET' to your sway config"
  fi
  command -v swaymsg >/dev/null && swaymsg reload >/dev/null 2>&1 || true
fi

if ! command -v codex >/dev/null; then
  warn "Codex CLI not found. To use a ChatGPT Plus/Pro subscription (no API key):"
  warn "  npm install -g @openai/codex && codex login"
fi

say "installed. Next:"
echo "  codex login                  (ChatGPT Plus/Pro, no API key) — or export ANTHROPIC_API_KEY / OPENAI_API_KEY"
echo "  gamebuddy doctor"
echo "  gamebuddy                      # first run opens the onboarding wizard"
echo "  systemctl --user enable --now gamebuddy   # optional autostart"
echo "  gamebuddy update                          # later: pull the latest release (daily check is on)"
