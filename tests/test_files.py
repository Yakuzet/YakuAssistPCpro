import pytest

from yakupc.tools import files


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for d in ["Documents/Stories/eski", "Documents/Apps/Tool", "Documents/Projects", "Downloads", "Desktop",
              "Users/Public", "Users/me/Downloads", "Music", "Pictures", "Videos", "Profile/Downloads"]:
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    (tmp_path / "Documents/Stories/ilk.txt").write_text("merhaba", encoding="utf-8")
    (tmp_path / "Documents/notlar.txt").write_text("x", encoding="utf-8")
    roots = {"documents": "Documents", "downloads": "Downloads", "desktop": "Desktop", "users": "Users",
             "profile": "Profile", "music": "Music", "pictures": "Pictures", "videos": "Videos"}
    monkeypatch.setattr(files, "known_folder", lambda k: tmp_path / roots.get(k, k))
    return tmp_path


def rel(tree, segs, **kw):
    return [p.relative_to(tree).as_posix() for p in files.resolve(segs, **kw)]


@pytest.mark.parametrize("segs", [
    ["documents", "hikaye|hikayeler|story|stories"],
    ["dokumanlarim", "hikaye"],
    ["belgelerim", "hikayeler"],
    ["hikayeler"],
])
def test_turkish_story_folder(tree, segs):
    assert rel(tree, segs)[0] == "Documents/Stories"


def test_apps_synonym(tree):
    assert rel(tree, ["belgeler", "uygulamalar"])[0] == "Documents/Apps"


@pytest.mark.parametrize("segs", [
    ["kullanicilar", "me", "indirilenler"],
    ["kullanıcılardaki", "me", "indirilenlere"],
    ["users", "me", "downloads"],
])
def test_users_folder_is_not_profile(tree, segs):
    assert rel(tree, segs)[0] == "Users/me/Downloads"


def test_root_of_known_words(tree):
    assert files.root_of("kullanıcılar") == tree / "Users"
    assert files.root_of("kullanıcı klasörüm") == tree / "Profile"
    assert files.root_of("masaüstündeki") == tree / "Desktop"
    assert files.root_of("indirilenlere") == tree / "Downloads"
    assert files.root_of("hikaye") is None


def test_only_root(tree):
    assert rel(tree, ["indirilenler"]) == ["Downloads"]


def test_absolute_path_and_file(tree):
    assert rel(tree, [str(tree / "Documents"), "Stories", "ilk"]) == ["Documents/Stories/ilk.txt"]


def test_file_inside_known_folder(tree):
    assert rel(tree, ["documents", "notlar"]) == ["Documents/notlar.txt"]


def test_want_files_false_skips_files(tree):
    assert rel(tree, ["documents", "notlar"], want_files=False) == []


def test_missing(tree):
    assert rel(tree, ["documents", "yokboyle"]) == []
    assert files.resolve([]) == []


def test_string_path(tree):
    assert rel(tree, "documents/hikaye") == ["Documents/Stories"]


def test_listing(tree):
    items, nd, nf = files.listing(tree / "Documents")
    assert (nd, nf) == (3, 1)
    assert [i["name"] for i in items] == ["Apps", "Projects", "Stories", "notlar.txt"]


def test_read_text(tree):
    assert files.read_text(tree / "Documents/Stories/ilk.txt") == "merhaba"


@pytest.mark.parametrize("segment", ["C:", "c", "C diskinde", "c diskine", "C diskindeki", "c sürücüsündeki", "C'de", "c diski"])
def test_root_of_drive_phrases(segment):
    assert files.root_of(segment) == files.Path("C:\\")


@pytest.mark.parametrize("segment", ["da", "oyunlar", "hikaye"])
def test_root_of_non_drive(segment, monkeypatch, tmp_path):
    monkeypatch.setattr(files, "known_folder", lambda k: tmp_path / k)
    assert files.root_of(segment) is None
