import time

from yakupc.brain.agent import Agent


class FakeTools:
    def __init__(self):
        self.turn = 1
        self.calls = []
        self._draft = {"app": "whatsapp", "text": "selam", "at": time.time()}

    def run(self, tool, args):
        self.calls.append((tool, args))
        return {"ok": True, "msg": "tamam"}

    def _ask_confirm(self, key):
        self.asked_key = key


class FakeScroller:
    active = False


class FakeYT:
    scroller = FakeScroller()


class FakeUI:
    def action(self, *a):
        pass


def make():
    a = object.__new__(Agent)
    a.tools = FakeTools()
    a.youtube = FakeYT()
    a.ui = FakeUI()
    return a


def test_yes_sends_pending_draft():
    a = make()
    r = a._fast("evet gönder")
    assert a.tools.calls == [("message", {"confirmed": True})] and r["say"]


def test_no_cancels_pending_draft():
    a = make()
    a._fast("yok gönderme")
    assert a.tools.calls == [("message", {"op": "cancel"})]


def test_yes_after_unhandled_turn_reads_text_back_first():
    a = make()
    a.tools._draft["reconfirm"] = True
    r = a._fast("evet")
    assert a.tools.calls == [] and r["ask"] and "selam" in r["say"]
    a._fast("evet")
    assert a.tools.calls == [("message", {"confirmed": True})]


def test_old_draft_is_ignored():
    a = make()
    a.tools._draft["at"] = time.time() - 900
    assert a._fast("evet") is None and a.tools.calls == []
