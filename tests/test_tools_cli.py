from gamebuddy.cli import hyprland_config, main
from gamebuddy.tools.web import html_to_text


def test_html_to_text():
    html = "<html><head><style>x{}</style><script>bad()</script></head><body><h1>Title</h1><p>Hello&nbsp;<b>world</b></p></body></html>"
    text = html_to_text(html)
    assert "bad()" not in text and "Title" in text and "Hello world" in text


def test_hyprland_config_variants():
    legacy = hyprland_config("legacy")
    assert "windowrulev2 = pin, class:^(gamebuddy)$" in legacy
    assert "bind = ALT, V, exec, gamebuddy ptt start" in legacy
    assert "bindr = ALT, V, exec, gamebuddy ptt stop" in legacy
    new = hyprland_config("v053")
    assert "match:class ^(gamebuddy)$, match:initial_title ^(GameBuddy)$, pin on" in new
    lua = hyprland_config("lua")
    assert "hl.window_rule" in lua


def test_overlay_rules_do_not_apply_to_dialogs():
    from gamebuddy.cli import sway_config

    for syntax, match in (
        ("legacy", "initialTitle:^(GameBuddy)$"),
        ("v053", "match:initial_title ^(GameBuddy)$"),
        ("lua", 'initial_title = "^(GameBuddy)$"'),
    ):
        rules = [line for line in hyprland_config(syntax).splitlines() if "class" in line]
        assert rules and all(match in line for line in rules)
    assert '[app_id="gamebuddy" title="^GameBuddy$"]' in sway_config()


def test_cli_without_widget_running(capsys):
    assert main(["ptt", "start"]) == 3
    assert main(["config", "path"]) == 0
    assert "config.toml" in capsys.readouterr().out
    assert main(["hyprland-config", "--syntax", "legacy"]) == 0


def test_capture_confirmation_prints_a_tamed_title(capsys, tmp_path, monkeypatch):
    # A window title is foreign text: an OSC sequence inside it would drive the
    # terminal the moment the confirmation prints it raw.
    import io

    from PIL import Image

    from gamebuddy.capture import Rect, WindowInfo

    class _Backend:
        def list_windows(self):
            return [WindowInfo("0x1", "Game \x1b]0;owned\x07title", "game", Rect(0, 0, 32, 32))]

        def capture(self, _window):
            png = io.BytesIO()
            Image.new("RGB", (32, 32), (1, 2, 3)).save(png, "PNG")
            return png.getvalue()

    monkeypatch.setattr("gamebuddy.capture.get_backend", lambda _name: _Backend())
    out = tmp_path / "shot.jpg"

    assert main(["capture", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    # display_text strips the control bytes; the payload stays as inert text.
    assert "\x1b" not in printed and "\x07" not in printed
    assert "Game" in printed
    assert out.exists()
