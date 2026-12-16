import pytest

from yakupc.brain.agent import Agent


class Scroller:
    def __init__(self):
        self.active = False


class YouTube:
    def __init__(self, has_window=True):
        self.scroller = Scroller()
        self.has_window = has_window
        self.keys = []
        self.stopped = 0

    def window(self, browser=None):
        return 1 if self.has_window else None

    def key(self, op):
        self.keys.append(op)

    def stop_scroll(self):
        self.stopped += 1
        self.scroller.active = False


class Ui:
    def __init__(self):
        self.live_calls = []

    def live(self, on):
        self.live_calls.append(on)

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture
def agent():
    return Agent(settings=None, llm=None, speaker=None, listener_ref=lambda: None, apps=None,
                 youtube=YouTube(), memory=None, personas=None, ui=Ui())


@pytest.mark.parametrize("text", ["dur", "Dur.", "tamam dur", "yeter", "tamam", "dur artık", "durr", "Hey dur", "bekle"])
def test_stop_words_while_scrolling(agent, text):
    agent.youtube.scroller.active = True
    r = agent._fast(text)
    assert r is not None and r.get("done")
    assert agent.youtube.stopped == 1


def test_stop_word_without_scroll_goes_to_llm(agent):
    assert agent._fast("dur") is None
    assert agent.youtube.stopped == 0


@pytest.mark.parametrize("text", ["tamam kapanabilirsin", "Kapanabilirsin.", "görüşürüz", "sağ ol kapanabilirsin",
                                  "tamam şimdilik bu kadar", "teşekkürler artık kapanabilirsin", "uyuyabilirsin"])
def test_end(agent, text):
    r = agent._fast(text)
    assert r is not None and r.get("end")


@pytest.mark.parametrize("text", ["kapanabilirsin ama önce müziği kapat", "programı kapat", "bugün hava nasıl"])
def test_not_end(agent, text):
    r = agent._fast(text)
    assert r is None or not r.get("end")


@pytest.mark.parametrize("text", ["canlı sohbet başlat", "Canlı sohbeti aç", "hadi canlı sohbet yapalım", "canlı muhabbet başlat"])
def test_live_chat(agent, text):
    r = agent._fast(text)
    assert r is not None and r.get("say")
    assert agent.live is True
    assert agent.ui.live_calls == [True]


@pytest.mark.parametrize("text,op", [
    ("tam ekran yap", "fullscreen"), ("Tam ekran", "fullscreen"), ("tam ekrana al", "fullscreen"),
    ("tam ekrandan çık", "exit_fullscreen"), ("sinema modu", "theater"), ("sinema moduna al", "theater"),
    ("videoyu durdur", "pause"), ("devam et", "resume"), ("sonraki video", "next"), ("sessize al", "mute"),
    ("lütfen tam ekran yap", "fullscreen"), ("altyazıyı aç", "captions"),
])
def test_youtube_shortcuts(agent, text, op):
    r = agent._fast(text)
    assert r == {"say": ""}
    assert agent.youtube.keys == [op]


def test_youtube_shortcut_without_window_goes_to_llm():
    a = Agent(settings=None, llm=None, speaker=None, listener_ref=lambda: None, apps=None,
              youtube=YouTube(has_window=False), memory=None, personas=None, ui=Ui())
    assert a._fast("tam ekran yap") is None


@pytest.mark.parametrize("text", ["YouTube'u aç", "Steam'i aç", "bilgisayarım kaç GB RAM var", "dokümanlarımı aç"])
def test_regular_commands_go_to_llm(agent, text):
    assert agent._fast(text) is None
