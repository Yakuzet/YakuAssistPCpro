from yakupc.tools import registry


def make(monkeypatch):
    calls = []
    monkeypatch.setattr(registry.system, "power", lambda op: calls.append(op))
    t = object.__new__(registry.Tools)
    t.turn = 1
    return t, calls


def test_unprompted_confirm_is_ignored(monkeypatch):
    t, calls = make(monkeypatch)
    r = t.t_power("shutdown", confirmed=True)
    assert not r["ok"] and calls == []


def test_same_turn_confirm_is_ignored(monkeypatch):
    t, calls = make(monkeypatch)
    t.t_power("shutdown")
    t.t_power("shutdown", confirmed=True)
    assert calls == []


def test_confirm_after_user_turn(monkeypatch):
    t, calls = make(monkeypatch)
    t.t_power("restart")
    t.turn += 1
    r = t.t_power("restart", confirmed=True)
    assert r["ok"] and calls == ["restart"]


def test_confirm_is_per_operation(monkeypatch):
    t, calls = make(monkeypatch)
    t.t_power("restart")
    t.turn += 1
    t.t_power("shutdown", confirmed=True)
    assert calls == []
