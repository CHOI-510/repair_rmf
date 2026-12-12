"""Preflight evidence and read-only observer regressions."""
import json
import os
from pathlib import Path
import subprocess
import sys

from PIL import Image
import pytest
import yaml

from repair_rmf.l1_observer import STILL_ANGULAR, STILL_LINEAR
from repair_rmf.l1_preflight import LIFECYCLE, check_waypoints, preflight_result
from repair_rmf import tf_pose

CLI = Path(__file__).resolve().parents[1] / 'scripts' / 'verify_poc3.py'


@pytest.fixture
def synthetic_evidence(tmp_path):
    # Deliberately artificial coordinates and raster for tests only.
    metadata = {'image': 'synthetic.pgm', 'resolution': 1, 'origin': [0, 0, 0],
                'free_thresh': 0.25, 'occupied_thresh': 0.65, 'negate': 0}
    map_path = tmp_path / 'shop.yaml'
    map_path.write_text(yaml.safe_dump(metadata))
    raster = Image.new('L', (8, 8), 255)
    raster.putpixel((5, 6), 0)
    raster.save(tmp_path / metadata['image'])

    graph_path = tmp_path / 'graph.yaml'
    graph_path.write_text(yaml.safe_dump({'levels': {'L1': {'vertices': [
        [1.5, 1.5, {'name': 'charge_A'}], [3.5, 1.5, {'name': 'charge_B'}],
    ]}}}))
    evidence_path = tmp_path / 'evidence.json'
    evidence = {'frame': 'map',
                'scene_to_map': {'xy_yaw': [1, 0, 0], 'source': 'synthetic transform fixture',
                                 'reviewer': 'fixture'},
                'waypoints': {
                    'charge_A': {'scene_xy': [0.5, 1.5], 'map_xy_yaw': [1.5, 1.5, 0],
                                 'source': 'synthetic A fixture'},
                    'charge_B': {'scene_xy': [2.5, 1.5], 'map_xy_yaw': [3.5, 1.5, 0],
                                 'source': 'synthetic B fixture'},
                }}
    evidence_path.write_text(json.dumps(evidence))
    return map_path, graph_path, evidence_path, evidence


def test_stationary_thresholds_and_source_cli(tmp_path):
    assert STILL_ANGULAR == tf_pose.STILL_ANGULAR == 0.05
    assert STILL_LINEAR == tf_pose.STILL_LINEAR == 0.02
    # A stale workspace package must not shadow source-mode Observer and TF.
    old = tmp_path / 'repair_rmf'
    old.mkdir()
    (old / '__init__.py').write_text('')
    (old / 'tf_pose.py').write_text('MAX_AGE_SEC = 0.5\n')
    trace = tmp_path / 'trace.jsonl'
    trace.write_text(json.dumps(dict(stale_reason='', stale_transition=True,
                                     sensor_blockers=[], wall_monotonic=1)) + '\n')
    output = subprocess.check_output([sys.executable, str(CLI), 'report', '--trace', str(trace)],
                                     cwd=tmp_path, env={**os.environ, 'PYTHONPATH': str(tmp_path)})
    assert json.loads(output)['samples_by_reason'] == {'fresh': 1}


def test_both_measured_points_are_required(synthetic_evidence):
    map_path, graph_path, evidence_path, evidence = synthetic_evidence
    assert check_waypoints(map_path, graph_path, evidence_path)['blockers'] == []
    del evidence['waypoints']['charge_B']
    evidence_path.write_text(json.dumps(evidence))
    assert check_waypoints(map_path, graph_path, evidence_path)['blockers'] == [
        'charge_B_measurement_missing',
    ]


@pytest.mark.parametrize(('change', 'reason'), [
    ({'scene_xy': [3.5, 1.5]}, 'charge_B_scene_map_mismatch'),
    ({'map_xy_yaw': [4.5, 1.5, 0]}, 'charge_B_graph_map_mismatch'),
    ({'map_xy_yaw': [5.5, 1.5, 0]}, 'charge_B_measurement_not_free'),
    ({'map_xy_yaw': [float('nan'), 1.5, 0]}, 'charge_B_measurement_missing'),
    ({'source': ''}, 'charge_B_measurement_missing'),
])
def test_bad_measurement_blocks(synthetic_evidence, change, reason):
    map_path, graph_path, evidence_path, evidence = synthetic_evidence
    evidence['waypoints']['charge_B'].update(change)
    evidence_path.write_text(json.dumps(evidence))
    assert reason in check_waypoints(map_path, graph_path, evidence_path)['blockers']


def test_fake_runtime_gates():
    waypoints = {'blockers': [], 'image_cells_top_left': {}}
    sample = dict(sensor_blockers=[], frame_chain_observed=True, amcl_initialized=True,
                  stationary_sample=True, nav2_lifecycle=dict.fromkeys(LIFECYCLE, 'active'),
                  move_to_available=True)
    assert preflight_result(sample, waypoints)['verdict'] == 'PASS'
    for change in (
        {'sensor_blockers': ['clock_not_advancing_or_ambiguous']},
        {'sensor_blockers': ['odom_unavailable_or_stale']},
        {'frame_chain_observed': False},
        {'amcl_initialized': False},
        {'stationary_sample': False},
        {'nav2_lifecycle': {}},
        {'move_to_available': False},
    ):
        assert preflight_result({**sample, **change}, waypoints)['verdict'] == 'BLOCKED'
    assert preflight_result(sample, {'blockers': ['charge_B_measurement_missing']})[
        'verdict'] == 'BLOCKED'


def test_graph_cannot_substitute_for_evidence(synthetic_evidence):
    map_path, graph_path, evidence_path, _ = synthetic_evidence
    evidence_path.write_text(json.dumps({'charge_A': [1.5, 1.5], 'charge_B': [3.5, 1.5]}))
    result = check_waypoints(map_path, graph_path, evidence_path)
    assert 'charge_B_measurement_missing' in result['blockers']


def test_graph_vertices_are_checked_against_the_raster(synthetic_evidence):
    map_path, graph_path, evidence_path, _ = synthetic_evidence
    graph = yaml.safe_load(graph_path.read_text())
    vertices = graph['levels']['L1']['vertices']
    vertices[1][0] = 5.5
    graph_path.write_text(yaml.safe_dump(graph))
    result = check_waypoints(map_path, graph_path, evidence_path)
    assert 'charge_B_graph_not_free' in result['blockers']
    assert 'charge_B_graph_map_mismatch' in result['blockers']
