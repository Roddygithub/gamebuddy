"""Nothing the model or the user types reaches Qt unbounded."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QApplication

from gamebuddy.i18n import Translator
from gamebuddy.ui import widget as widget_module
from gamebuddy.ui.widget import BUBBLE_LIMIT, FEED_BUBBLES, PIN_LINES, BuddyWidget, md_to_html


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def widget(qapp):
    w = BuddyWidget(Translator("en"), "Buddy", "ALT, V", 420, 640, mode="panel", compact_orb=False)
    yield w
    w.close()


def test_markdown_is_capped_before_qt_parses_it():
    html = md_to_html("word " * (BUBBLE_LIMIT * 2))
    assert len(html) < BUBBLE_LIMIT * 4  # budget applied, not the full input


def test_only_web_links_survive():
    html = md_to_html("[x](javascript:alert(1)) and [ok](https://example.com)")
    assert "javascript:" not in html
    assert "https://example.com" in html


def test_model_images_never_reach_qt():
    # Qt resolves an image source while rendering the bubble: a local device
    # would be read whole, without a click. The alt text stays, the source goes.
    html = md_to_html("look ![zero](file:///dev/zero) and ![ok](https://example.com/a.png)")
    assert "dev/zero" not in html
    assert "example.com/a.png" not in html
    assert "<img" not in html.lower()
    assert "look" in html
    assert "zero" in html  # alt text survives


def test_reference_style_images_never_reach_qt(qapp):
    # A definition does not match the inline pattern: `![alt][ref]` plus
    # `[ref]: file:///dev/zero` must still lose the source, keep the alt text.
    html = md_to_html("look ![zero][r] now\n\n[r]: file:///dev/zero")
    assert "dev/zero" not in html
    assert "<img" not in html.lower()
    assert "look" in html
    assert "zero" in html  # alt text survives
    caption = widget_module._plain("![zero][r]\n\n[r]: file:///dev/zero")
    assert "zero" in caption and "file:" not in caption


def test_model_documents_never_resolve_a_resource(qapp):
    # The boundary itself: whatever the regexes miss cannot make Qt read a
    # local device, because the document answers no resource load at all.
    url = QUrl("file:///dev/zero")
    doc = widget_module._TextOnlyDocument()
    doc.setMarkdown("![zero][r]\n\n[r]: file:///dev/zero")
    image = QTextDocument.ResourceType.ImageResource
    assert doc.loadResource(image, url) is None
    assert doc.loadResource(image, QUrl("https://example.com/a.png")) is None
    assert doc.resource(image, url) in (None, "")


def test_images_in_pinned_content_are_dropped_too(widget):
    widget.show_pin("t", "![zero](file:///dev/zero)")
    assert "dev/zero" not in widget.pin_body.toHtml()


def test_typed_text_stays_literal(widget):
    label = widget.add_bubble("<b>not bold</b> 500 < 600", "user")
    assert label.textFormat() == Qt.PlainText
    assert label.text() == "<b>not bold</b> 500 < 600"


def test_error_text_stays_literal(widget):
    label = widget.add_bubble("`code` <not a tag>", "error")
    assert label.textFormat() == Qt.PlainText


def test_the_feed_keeps_a_bounded_number_of_bubbles(widget):
    for i in range(FEED_BUBBLES + 25):
        widget.add_bubble(f"advice {i}", "bro")
    assert widget.feed_layout.count() - 1 == FEED_BUBBLES


def test_pinned_content_is_row_and_size_bounded(widget):
    widget.show_pin("Title", "\n".join(f"line {i}" for i in range(PIN_LINES + 300)))
    assert widget.pin_body.toPlainText().count("\n") <= PIN_LINES + 2
