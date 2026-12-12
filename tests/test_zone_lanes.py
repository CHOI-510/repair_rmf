import pytest

from repair_rmf.zone_lanes import ZoneLanes


def test_overlapping_lanes_open_only_after_the_last_zone_is_released():
    calls = []
    z = ZoneLanes({'a': [0, 1], 'b': [1, 2]}, 3, lambda i: calls.append(('close', i)),
                  lambda i: calls.append(('open', i)))
    assert z.apply(['a']) == [0, 1] and z.apply(['a', 'b', 'unknown']) == [0, 1, 2]
    assert z.apply(['b']) == [1, 2] and z.apply(['b']) == [1, 2] and z.apply([]) == []
    assert calls == [('close', [0, 1]), ('close', [2]), ('open', [0]), ('open', [1, 2])]


@pytest.mark.parametrize('mapping', [{}, {'a': []}, {'a': [3]}, {'a': ['0']}])
def test_bad_mapping_is_refused_at_start(mapping):
    with pytest.raises(ValueError):
        ZoneLanes(mapping, 3, print, print)
