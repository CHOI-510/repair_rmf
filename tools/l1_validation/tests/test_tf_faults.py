"""Drive the production TfPose with independent Fake sim and monotonic clocks."""
import pytest

from repair_rmf.tf_pose import TfPose


class FakeWall:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def stream():
    wall = FakeWall()
    state = TfPose(wall=wall)
    state.on_clock(10)
    state.on_localization('map')
    state.update(9.95, 1, 2, 0)
    return state, wall


def test_stationary_pose_without_periodic_localization(stream):
    state, wall = stream
    for second in range(11, 15):
        wall.now += 0.3
        state.on_clock(second)
        state.update(second - 0.05, 1, 2, 0)
        assert state.get() == (1, 2, 0)


@pytest.mark.parametrize('stamp', [9.49, 10.21])
def test_old_and_future_transforms(stamp):
    state = TfPose(wall=FakeWall())
    state.on_localization('map')
    state.on_clock(10)
    state.update(stamp, 1, 2, 0)
    assert state.stale_reason() == 'tf_stale'
    assert state.get() is None


def test_interrupted_transform_and_recovery(stream):
    state, wall = stream
    wall.now += 1.01
    state.on_clock(10.1)
    state.update(9.95, 9, 9, 9)
    assert state.stale_reason() == 'tf_not_advancing'
    assert state.get() is None
    state.update(10.05, 1, 2, 0)
    assert state.get() == (1, 2, 0)


def test_pause_resume_and_reset(stream):
    state, wall = stream
    wall.now += 1.01
    assert state.stale_reason() == 'clock_stopped'
    assert state.get() is None
    state.on_clock(11)
    assert state.stale_reason() == 'tf_stale'
    state.update(11, 2, 2, 0)
    assert state.get() == (2, 2, 0)
    assert state.on_clock(1)
    state.update(1, 1, 2, 0)
    state.on_localization('odom')
    assert state.stale_reason() == 'not_localized'
    state.on_localization('map')
    assert state.get() == (1, 2, 0)
