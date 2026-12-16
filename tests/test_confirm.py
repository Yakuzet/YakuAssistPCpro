import time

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


def test_confirm_after_model_asked(monkeypatch):
    t, calls = make(monkeypatch)
    t.asked = (time.time(), 1)
    t.turn = 2
    r = t.t_power("shutdown", confirmed=True)
    assert r["ok"] and calls == ["shutdown"]


def test_model_asked_long_ago_is_ignored(monkeypatch):
    t, calls = make(monkeypatch)
    t.asked = (time.time(), 1)
    t.turn = 3
    t.t_power("shutdown", confirmed=True)
    assert calls == []
