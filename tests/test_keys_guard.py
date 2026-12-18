from yakupc.tools import winput


def test_keys_stop_when_window_loses_focus(monkeypatch):
    sent = []
    state = {"fg": 1}
    monkeypatch.setattr(winput.user32, "GetForegroundWindow", lambda: state["fg"], raising=False)
    monkeypatch.setattr(winput, "focus", lambda h: False)
    monkeypatch.setattr(winput, "press", lambda c: sent.append(c))
    monkeypatch.setattr(winput, "type_text", lambda t, delay=0: sent.append(t))
    k = winput.Keys(1)
    k.press("ctrl+a")
    state["fg"] = 2
    try:
        k.press("delete")
        raised = False
    except winput.NotFocused:
        raised = True
    assert raised and sent == ["ctrl+a"]


def test_keys_type_checks_between_chunks(monkeypatch):
    sent = []
    calls = {"n": 0}

    def fg():
        calls["n"] += 1
        return 1 if calls["n"] <= 2 else 2

    monkeypatch.setattr(winput.user32, "GetForegroundWindow", fg, raising=False)
    monkeypatch.setattr(winput, "focus", lambda h: False)
    monkeypatch.setattr(winput, "type_text", lambda t, delay=0: sent.append(t))
    try:
        winput.Keys(1).type("abcdefghijklmnopqrstuvwxyz")
    except winput.NotFocused:
        pass
    assert "".join(sent) == "abcdefghijklmnop"
