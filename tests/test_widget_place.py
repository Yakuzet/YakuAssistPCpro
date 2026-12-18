from yakupc.ui.desktop import avoid_icons


def test_moves_left_of_icon_column():
    icons = [(2464, 5, 2540, 75), (2464, 106, 2540, 176)]
    assert avoid_icons(2201, 18, 340, 118, True, icons, 0, 2560) == 2464 - 340 - 10


def test_keeps_place_without_overlap():
    assert avoid_icons(2201, 18, 340, 118, True, [(10, 10, 80, 80)], 0, 2560) == 2201


def test_left_corner_moves_right():
    assert avoid_icons(18, 18, 340, 118, False, [(5, 5, 80, 75)], 0, 2560) == 90
