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


@pytest.mark.parametrize("text", ["evet", "evet gönder", "gönder", "at", "tamam at", "olur", "yolla gitsin", "evet evet"])
def test_send_words(text):
    from yakupc.brain.agent import FAST_SEND
    assert FAST_SEND.match(norm(text))


@pytest.mark.parametrize("text", ["hayır", "gönderme", "vazgeçtim", "yok gönderme", "iptal et", "boşver"])
def test_drop_words(text):
    from yakupc.brain.agent import FAST_DROP
    assert FAST_DROP.match(norm(text))


@pytest.mark.parametrize("text", ["evet ama sonuna nasılsın ekle", "atma şunu yaz", "gönder ve discordu kapat", "tamam kapanabilirsin"])
def test_mixed_answers_go_to_model(text):
    from yakupc.brain.agent import FAST_DROP, FAST_SEND
    assert not FAST_SEND.match(norm(text)) and not FAST_DROP.match(norm(text))


def _pl(*names):
    return [(n, None, "") for n in names]


@pytest.mark.parametrize("query,names,want,opts", [
    ("yeniz", ("yenif", "Chill", "Rock"), None, ["yenif"]),
    ("yenig", ("Yenix", "Yeniw", "Chill"), None, ["Yenix", "Yeniw"]),
    ("yenix", ("Yenix", "Yeniw"), "Yenix", []),
    ("yeni x", ("Yenix", "Yeniw"), "Yenix", []),
    ("chill", ("Chill", "Rock"), "Chill", []),
    ("caz", ("Rock", "Pop"), None, []),
])
def test_playlist_match_asks_unless_sure(query, names, want, opts):
    from yakupc.tools import ytmusic
    hit, options = ytmusic._best(query, _pl(*names))
    assert (hit[1] if hit else None) == want and options == opts
