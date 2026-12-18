import time

from yakupc.tools import messaging, registry


def make(monkeypatch):
    sent, typed = [], []

    def draft(app, to, text, server=None, opener=None):
        typed.append((app, to, text))
        return {"ok": True, "msg": "yazıldı", "need_confirm": True,
                "draft": {"app": messaging.app_key(app), "hwnd": 1, "title": to, "text": messaging._flat(text)}}

    monkeypatch.setattr(registry.messaging, "draft", draft)
    monkeypatch.setattr(registry.messaging, "send", lambda d: sent.append(d["text"]) or {"ok": True, "msg": "gönderildi"})
    monkeypatch.setattr(registry.messaging, "cancel", lambda d: {"ok": True, "msg": "silindi"})
    t = object.__new__(registry.Tools)
    t.turn = 1
    return t, sent, typed


def test_first_call_only_drafts(monkeypatch):
    t, sent, typed = make(monkeypatch)
    r = t.t_message(app="whatsapp", to="Ahmet", text="selam", confirmed=True)
    assert not r["ok"] and r["need_confirm"] and typed and sent == []


def test_confirm_in_same_turn_does_not_send(monkeypatch):
    t, sent, _ = make(monkeypatch)
    t.t_message(app="whatsapp", to="Ahmet", text="selam")
    r = t.t_message(confirmed=True)
    assert not r["ok"] and sent == []


def test_confirm_after_user_answer_sends(monkeypatch):
    t, sent, _ = make(monkeypatch)
    t.t_message(app="whatsapp", to="Ahmet", text="selam")
    t.turn += 1
    r = t.t_message(confirmed=True)
    assert r["ok"] and sent == ["selam"]


def test_cancel_drops_draft(monkeypatch):
    t, sent, _ = make(monkeypatch)
    t.t_message(app="discord", to="genel", text="geliyorum")
    t.turn += 1
    t.t_message(op="cancel")
    t.turn += 1
    t.t_message(confirmed=True)
    assert sent == []


def test_stale_draft_is_not_sent(monkeypatch):
    t, sent, _ = make(monkeypatch)
    t.t_message(app="whatsapp", to="Ahmet", text="selam")
    t._draft["at"] = time.time() - 600
    t.turn += 1
    r = t.t_message(confirmed=True)
    assert not r["ok"] and sent == []


def test_changed_text_redrafts_instead_of_sending(monkeypatch):
    t, sent, typed = make(monkeypatch)
    t.t_message(app="whatsapp", to="Ahmet", text="selam")
    t.turn += 1
    r = t.t_message(app="whatsapp", to="Ahmet", text="selam nasılsın", confirmed=True)
    assert not r["ok"] and sent == [] and typed[-1][2] == "selam nasılsın"


def test_app_aliases():
    assert messaging.app_key("Watsap") == "whatsapp"
    assert messaging.app_key("diskord") == "discord"
    assert messaging.app_key("Claude") == "claude"
    assert messaging.app_key("telegram") is None


def test_when_tr():
    from yakupc.tools.messaging import when_tr
    assert when_tr("14:05") == "bugün saat 14:05"
    assert when_tr("Yesterday") == "dün"
    assert when_tr("Friday") == "geçen cuma"
    assert when_tr("12/11/2026") == "12/11/2026 tarihinde"


def test_unread_pattern():
    from yakupc.tools.messaging import WA_UNREAD
    assert WA_UNREAD.search("Ayşe, 14:05, selam, 3 unread messages").group(1) == "3"
    assert WA_UNREAD.search("1 okunmamış mesaj").group(1) == "1"
    assert not WA_UNREAD.search("Ayşe, 14:05, selam")
