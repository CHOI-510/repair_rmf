"""Static checks use a synthetic fixture map and no deployment coordinates."""
import pytest
from PIL import Image
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prepare_graph import prepare, unique_object


@pytest.fixture
def floor(tmp_path):
    path = tmp_path / 'map.yaml'
    path.write_text('image: map.pgm\nresolution: 1.0\norigin: [0, 0, 0]\n'
                    'negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n')
    image = Image.new('L', (4, 4), 255)
    image.putpixel((2, 2), 0)
    image.save(tmp_path / 'map.pgm')
    return path


def test_preserves_measured_points(floor):
    measured = {'charge_A': [0.5, 0.5], 'fake_target': [1.5, 1.5]}
    graph = prepare(floor, measured, 'fake_target')['levels']['L1']
    assert [vertex[:2] for vertex in graph['vertices']] == list(measured.values())
    assert graph['lanes'] == [[0, 1, {}], [1, 0, {}]]


@pytest.mark.parametrize('point', [None, [float('nan'), 1], [5, 0], [2.5, 1.5]])
def test_rejects_missing_or_bad_measurement(floor, point):
    measured = {'charge_A': [0.5, 0.5]}
    if point is not None:
        measured['fake_target'] = point
    with pytest.raises(ValueError):
        prepare(floor, measured, 'fake_target')


def test_rejects_duplicate_measurement_key():
    with pytest.raises(ValueError, match='duplicate'):
        unique_object([('charge_A', [0, 0]), ('charge_A', [1, 1])])
