import pytest

from yakupc.tools import wawatch


@pytest.mark.parametrize("name,want", [("Mama", "Mama'dan"), ("Ayşe", "Ayşe'den"), ("Ahmet", "Ahmet'ten"),
                                       ("Notlar", "Notlar'dan"), ("Burak", "Burak'tan"), ("Ece", "Ece'den")])
def test_from_suffix(name, want):
    assert wawatch.from_suffix(name) == want


@pytest.mark.parametrize("preview,text", [
    ("https://youtu.be/abc", False), ("www.site.com/x", False), ("Photo", False), ("Fotoğraf", False),
    ("akşam yemeğe gel", True), ("bak şuna https://x.com/a", True), ("Mama: https://x.com/a", False), ("ok", True),
])
def test_is_text(preview, text):
    assert wawatch.is_text(preview) is text


def test_sound_key():
    assert wawatch.sound_key("zil sesi") == "zil"
    assert wawatch.sound_key("yok") is None
    assert wawatch.sound_key("bilmediğim bir ses") == "ding"


def _w(tmp_path, monkeypatch, rules):
    monkeypatch.setattr(wawatch.JsonStore, "save", lambda self: None)
    w = wawatch.Watcher(lambda ev: None)
    w.store.data = {"rules": rules}
    return w


def snap(name, unread, preview):
    from yakupc.textmatch import norm
    return {norm(name): {"name": name, "when": "14:05", "unread": unread, "preview": preview}}


def test_check_announces_only_new_and_respects_only_text(tmp_path, monkeypatch):
    w = _w(tmp_path, monkeypatch, [{"name": "Mama", "only_text": True, "sound": "ding"}])
    assert w.check(snap("Mama", 1, "eski mesaj")) == []
    assert w.check(snap("Mama", 1, "eski mesaj")) == []
    assert w.check(snap("Mama", 2, "https://x.com/a")) == []
    ev = w.check(snap("Mama", 3, "yemek hazır"))
    assert len(ev) == 1 and ev[0]["text"] and ev[0]["name"] == "Mama"
    assert w.check(snap("Başkası", 5, "selam")) == []
    assert w.check(snap("Mama", 0, "yemek hazır")) == []


def test_say_last(tmp_path, monkeypatch):
    import time
    w = _w(tmp_path, monkeypatch, [])
    assert w.say_last() is None
    w.last = {"name": "Mama", "preview": "yemek hazır", "text": True, "at": time.time()}
    assert w.say_last() == "Mama şunu yazmış: yemek hazır"


def test_fast_read_pattern():
    from yakupc.brain.agent import FAST_READ
    for u in ("oku", "oku bakalim", "ne yazmis", "mesaji oku", "okur musun"):
        assert FAST_READ.match(u)
    assert not FAST_READ.match("kitap oku")
