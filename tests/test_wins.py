import pytest

from yakupc.tools import wins

W = [{"hwnd": 1, "stem": "firefox", "name": "Firefox", "title": "YouTube"},
     {"hwnd": 2, "stem": "claude", "name": "Claude", "title": "Claude"},
     {"hwnd": 3, "stem": "applicationframehost", "name": "Settings", "title": "Settings"},
     {"hwnd": 4, "stem": "node", "name": "Node.js JavaScript Runtime", "title": "server"}]


@pytest.mark.parametrize("q,want", [("ikinci", 2), ("ikinciyi", 2), ("3", 3), ("4.", 4), ("ilk", 1), ("dördüncü sıradaki", 4), ("node", None)])
def test_index_of(q, want):
    assert wins.index_of(q) == want


@pytest.mark.parametrize("targets,stems", [(["node"], ["node"]), (["firefox"], ["firefox"]), (["2"], ["claude"]),
                                           (["Settings", "Node.js"], ["applicationframehost", "node"])])
def test_match_sure(targets, stems):
    sure, unsure, missing = wins.match(targets, W)
    assert [i["stem"] for i in sure] == stems and not unsure and not missing


def test_match_missing():
    sure, unsure, missing = wins.match(["photoshop"], W)
    assert not sure and missing == ["photoshop"]


def test_match_two_same_app_windows_closes_both():
    two = W + [{"hwnd": 5, "stem": "firefox", "name": "Firefox", "title": "Docs"}]
    sure, unsure, _ = wins.match(["firefox"], two)
    assert {i["hwnd"] for i in sure} == {1, 5} and not unsure
