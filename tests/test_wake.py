import pytest

from yakupc.audio.wake import match


def test_accepts_with_rest_text():
    hit = match("Hey Yaku, YouTube'u aç", "hey yaku")
    assert hit is not None
    assert hit.rest == "YouTube'u aç"


@pytest.mark.parametrize("text", ["Hey yakup", "Haya ku", "hey yaku", "Hey Yaku.", "yaku"])
def test_accepts_variants(text):
    assert match(text, "hey yaku") is not None


@pytest.mark.parametrize("text", ["Yaku, Steam'i aç", "Yaku. Saat kaç?", "Yaku!", "Hey Yaku Steam'i aç", "hey yakup youtube aç"])
def test_name_called(text):
    assert match(text, "hey yaku") is not None


@pytest.mark.parametrize("text", ["Yaku da garip çevirmişler", "Yaku bunu bilmez", "Yakup geldi mi bugün"])
def test_name_in_sentence_is_not_a_call(text):
    assert match(text, "hey yaku") is None


@pytest.mark.parametrize("text", ["Bugün hava çok güzel", "Yakında gelirim", "Yakup nerede", "Yakup bey geldi mi", ""])
def test_rejects_unrelated(text):
    assert match(text, "hey yaku") is None


def test_rest_after_misheard_phrase():
    hit = match("hey yakup youtube aç", "hey yaku")
    assert hit is not None
    assert hit.rest == "youtube aç"


def test_other_phrase():
    hit = match("Hey köle, Steam'i aç", "hey köle")
    assert hit is not None
    assert hit.rest == "Steam'i aç"
    assert match("hey kole", "hey köle") is not None
    assert match("Bugün hava güzel", "hey köle") is None
    assert match("Hey Yaku", "hey köle") is None


def test_alternatives():
    assert match("selam asistan bana bak", "hey yaku", alternatives=["selam asistan"]) is not None


def test_prompt_echo_detection():
    from yakupc.audio.stt import Transcriber
    assert Transcriber._echoes("Hey Yaku.", "Hey Yaku.")
    assert Transcriber._echoes("Yaku", "Hey Yaku.")
    assert not Transcriber._echoes("Hey Yaku saat kaç?", "Hey Yaku.")
    assert not Transcriber._echoes("", "Hey Yaku.")
