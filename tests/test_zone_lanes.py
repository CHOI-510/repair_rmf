import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from std_msgs.msg import String

from repair_rmf.adapter import FleetAdapter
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


def test_control_owner_snapshot_closes_and_reopens_lanes():
    close, open_ = Mock(), Mock()
    adapter = SimpleNamespace(zone_lanes=ZoneLanes({'forklift_area': [1]}, 2, close, open_),
                              lane_ack=Mock(), get_logger=Mock())
    snapshots = [
        ({'forklift_area': 'forklift'}, [1]),
        ({'forklift_area': None}, None),
        ({}, []),
    ]
    for seq, (zones, closed) in enumerate(snapshots):
        adapter.lane_ack.reset_mock()
        FleetAdapter.on_zone_locks(adapter, String(data=json.dumps({'seq': seq, 'zones': zones})))
        if closed is None:
            adapter.lane_ack.publish.assert_not_called()
        else:
            assert json.loads(adapter.lane_ack.publish.call_args.args[0].data) == {
                'seq': seq, 'closed': closed,
            }
    close.assert_called_once_with([1])
    open_.assert_called_once_with([1])
