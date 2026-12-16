from yakupc.tools.apps import best_exe


def make(folder, files):
    for name, size in files.items():
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"0" * size)


def test_best_exe_skips_installers_and_crash_handlers(tmp_path):
    g = tmp_path / "Game"
    make(g, {"Game.exe": 1000, "setup.exe": 5_000_000, "unins000.exe": 100,
             "UnityCrashHandler64.exe": 2_000_000, "bin/CrashReporter.exe": 100, "readme.txt": 10})
    cands = best_exe(g, "game")
    assert cands[0][1].name == "Game.exe"
    assert all(p.suffix == ".exe" for _, p in cands)
    assert len(cands) == 5


def test_best_exe_uses_folder_name_when_hint_differs(tmp_path):
    g = tmp_path / "Hollow Knight"
    make(g, {"hollow_knight.exe": 1000, "UnityCrashHandler64.exe": 3_000_000, "Uninstall.exe": 200})
    assert best_exe(g, "oyun")[0][1].name == "hollow_knight.exe"


def test_best_exe_prefers_shallow_main_over_launcher(tmp_path):
    g = tmp_path / "Witcher"
    make(g, {"bin/x64/witcher3.exe": 1000, "launcher.exe": 1000, "redist/vc_redist.x64.exe": 1000})
    assert best_exe(g, "witcher 3")[0][1].name == "witcher3.exe"


def test_best_exe_empty(tmp_path):
    assert best_exe(tmp_path, "x") == []


def test_junk_filter_keeps_games_with_crash_in_name():
    from yakupc.tools.apps import JUNK
    assert not JUNK.search("Crash Bandicoot N. Sane Trilogy")
    assert not JUNK.search("Crash Team Racing Nitro-Fueled")
    for junk in ["Uninstall Foo", "Foo Crash Reporter", "UnityCrashHandler64", "Readme", "Setup"]:
        assert JUNK.search(junk)
