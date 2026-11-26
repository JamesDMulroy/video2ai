from video2ai import build_frame_times


def test_regular_grid_is_not_capped():
    times, capped = build_frame_times(100, [], 10, 1, 400)
    assert len(times) == 10
    assert times[0][0] == 0
    assert capped is False


def test_large_grid_is_capped():
    times, capped = build_frame_times(10000, [], 15, 1, 400)
    assert len(times) == 400
    assert capped is True


def test_scene_times_too_close_to_kept_times_are_dropped():
    times, _ = build_frame_times(30, [0.5, 1.2, 12.0], 10, 2, 400)
    values = [t for t, _ in times]
    assert 0.5 not in values
    assert 1.2 not in values
    assert 12.0 in values


def test_times_do_not_exceed_duration_minus_point_three():
    times, _ = build_frame_times(10.2, [10.0], 3, 0, 400)
    assert all(t <= 10.2 - 0.3 for t, _ in times)
