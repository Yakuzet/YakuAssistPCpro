import pytest

from yakupc.textmatch import best_matches, fold, name_score, norm, stems, synonyms_of


def test_fold_turkish_letters():
    assert fold("ÇĞIİÖŞÜ çğıiöşü") == "cgiiosu cgiiosu"


def test_fold_dotted_and_dotless_i():
    assert fold("IŞIK") == "isik"
    assert fold("İSTANBUL") == "istanbul"


def test_norm_strips_punctuation_and_keeps_apostrophe():
    assert norm("  YouTube’u   Aç! ") == "youtube'u ac"


@pytest.mark.parametrize("word,stem", [
    ("hikayeler", "hikaye"),
    ("klasörünün", "klasor"),
    ("uygulamalar", "uygulama"),
    ("indirilenlere", "indirilenler"),
    ("dokümanlarımdaki", "dokumanlarim"),
])
def test_stems_contains_root(word, stem):
    assert stem in stems(word)


def test_stems_apostrophe_cuts_suffix():
    assert stems("Steam'i") == ["steam"]


def test_synonyms_cross_language():
    assert "downloads" in synonyms_of("indirilenler")
    assert "apps" in synonyms_of("uygulamalar")
    assert "stories" in synonyms_of("hikayelerim")


@pytest.mark.parametrize("query,name", [
    ("hikaye", "hikayeler"),
    ("hikayeler", "hikaye"),
    ("app", "apps"),
    ("uygulamalar", "apps"),
    ("uygulamalar", "Applications"),
    ("indirilenler", "Downloads"),
    ("hikaye", "Stories"),
    ("belgelerim", "Documents"),
    ("counter strike 2", "Counter-Strike 2"),
    ("hesap makinesi|calculator", "Calculator"),
])
def test_name_score_matches(query, name):
    assert name_score(query, name) >= 0.85


@pytest.mark.parametrize("query,name", [
    ("hikaye", "Music"),
    ("uygulamalar", "Documents"),
    ("indirilenler", "Desktop"),
    ("steam", "Spotify"),
])
def test_name_score_rejects(query, name):
    assert name_score(query, name) < 0.62


def test_name_score_exact_and_ignores_extension():
    assert name_score("notlar", "notlar") == 1.0
    assert name_score("notlar", "notlar.txt") == 1.0


def test_name_score_empty():
    assert name_score("", "abc") == 0.0
    assert name_score("abc", "") == 0.0


def test_best_matches_orders_by_score():
    names = ["Music", "Downloads", "Desktop", "Documents"]
    res = best_matches("indirilenler", names)
    assert res and res[0][1] == "Downloads"
    assert all(n != "Music" for _, n in res)


@pytest.mark.parametrize("query,name", [
    ("uygulamalar", "AppData"),
    ("notlar", "Notion"),
])
def test_synonym_stems_do_not_match_unrelated_english_names(query, name):
    assert name_score(query, name) < 0.7
    assert name_score(query, name) < name_score(query, "Apps" if "uygulama" in query else "Notes")


def test_name_score_apostrophe_and_short_words():
    assert name_score("Steam'i", "Steam") >= 0.95
    assert name_score("kod", "kodlar") >= 0.9
    assert name_score("oyun", "Oyunlar") >= 0.9


def test_name_score_handles_empty_alternative():
    assert name_score("!!|", "Steam") == 0.0
    assert name_score("?? |steam", "Steam") >= 0.95
