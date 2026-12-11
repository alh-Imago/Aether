from vm.profile import Calibrator, level, profile


def test_calibrator_monotone_and_levels():
    c = Calibrator().fit([1, 2, 3, 4, 5, 6], [0, 1, 0, 1, 1, 1])
    ps = [c(x) for x in (0, 2, 3, 6, 9)]
    assert ps == sorted(ps) and ps[-1] == 1.0
    assert level(0.95) == "confident" and level(0.5) == "uncertain" and level(0.1) == "not one of mine"
    assert profile("a", "b", 1.0, 0.5, 0.8, 0.1)["finding"] is None
