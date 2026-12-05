"""Static frontend contracts; browser behavior is covered separately."""
from html.parser import HTMLParser
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "telegram_library" / "static"

class Page(HTMLParser):
    def __init__(self, name):
        super().__init__()
        self.ids = []
        self.feed((STATIC / name).read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])

def test_player_contract():
    page = Page("watch.html")
    assert len(page.ids) == len(set(page.ids))
    assert {"player", "playerControls", "restoreCustom", "nativeControls", "seek", "retry", "status", "directPlay", "compatiblePlay"} <= set(page.ids)

def test_library_contract():
    page = Page("index.html")
    assert len(page.ids) == len(set(page.ids))
    assert {"search", "settings", "cards", "detail", "setup", "historyDialog", "resumeCards"} <= set(page.ids)

def test_hidden_controls_rule():
    css = (STATIC / "cinema" / "experience.css").read_text()
    assert "[hidden]{display:none!important}" in css
