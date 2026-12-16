import pytest

from yakupc.brain.agent import FAST_END, Agent
from yakupc.textmatch import norm
from yakupc.tools import web


@pytest.mark.parametrize("name,url", [
    ("GitHub", "github.com"), ("Ekşi Sözlük", "eksisozluk.com"), ("ekşi sözlük sitesi", "eksisozluk.com"),
    ("Reddit|reddit", "reddit.com"), ("Gmail", "mail.google.com"),
])
def test_known_site(name, url):
    assert web.known_site(name) == url


@pytest.mark.parametrize("name", ["Steam", "Not Defteri", "Rocket League", "Discord", "x box"])
def test_not_a_site(name):
    assert web.known_site(name) is None


@pytest.mark.parametrize("text", ["şimdilik bu kadar teşekkürler", "tamam kapanabilirsin", "bu kadar sağ ol", "görüşürüz dostum"])
def test_fast_end(text):
    assert FAST_END.match(norm(text))


@pytest.mark.parametrize("text", ["bu kadar mı", "kapanış saatini söyle", "görüşürüz yazıp gönder"])
def test_not_fast_end(text):
    assert not FAST_END.match(norm(text))


def test_flat_setting_args():
    assert Agent._fix_args("set_setting", {"wake_phrase": "hey köle"}) == {"key": "wake_phrase", "value": "hey köle"}
    assert Agent._fix_args("set_setting", {"key": "corner", "value": "top-left"}) == {"key": "corner", "value": "top-left"}
    assert Agent._fix_args("open_app", {"name": "x"}) == {"name": "x"}
