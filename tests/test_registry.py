import pytest

from yakupc.tools import registry


class Out:
    spoken = "JBL Flip 5"

    def as_dict(self):
        return {"name": self.spoken, "kind": "harici hoparlör"}


@pytest.fixture
def tools(monkeypatch):
    calls = []

    def fake_switch(target):
        calls.append(target)
        if "hoparl" in target:
            return {"ok": False, "ask": True, "msg": "birden fazla uygun çıkış var", "options": [{"name": "a"}, {"name": "b"}]}
        return {"ok": True, "msg": "ses çıkışı JBL Flip 5 oldu", "device": Out().as_dict()}

    monkeypatch.setattr(registry.audio_out, "switch", fake_switch)
    monkeypatch.setattr(registry.audio_out, "current", lambda: Out())
    monkeypatch.setattr(registry.audio_out, "outputs", lambda: [])
    t = registry.Tools(None)
    t.switch_calls = calls
    return t


def test_audio_current_returns_data_so_agent_reports(tools):
    r = tools.run("audio_output", {"target": "şu an"})
    assert r["ok"] and r["data"]["device"]["name"] == "JBL Flip 5"
    assert tools.switch_calls == []


def test_audio_current_missing(tools, monkeypatch):
    monkeypatch.setattr(registry.audio_out, "current", lambda: None)
    assert not tools.run("audio_output", {"target": "şu an"})["ok"]


def test_audio_switch_choice(tools):
    r = tools.run("audio_output", {"target": "hoparlör"})
    assert not r["ok"] and r["need_choice"] and len(r["data"]["options"]) == 2
    r = tools.run("audio_output", {"target": "JBL"})
    assert r["ok"] and r["data"]["device"]["name"] == "JBL Flip 5"
    assert tools.switch_calls == ["hoparlör", "JBL"]


def test_tool_doc_names_have_handlers():
    from yakupc.brain.agent import TOOL_NAMES
    assert "audio_output" in TOOL_NAMES
    for name in TOOL_NAMES:
        assert hasattr(registry.Tools, "t_" + name), name
