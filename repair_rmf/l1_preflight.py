"""Read-only evidence checks for L1 robot1 preflight."""
import json
import math

REQUIRED_WAYPOINTS = ('charge_A', 'charge_B')
LIFECYCLE = ('map_server', 'amcl', 'controller_server', 'planner_server', 'bt_navigator',
             'velocity_smoother', 'collision_monitor')
ALIGNMENT_TOL_M = 0.05  # Existing PoC 3 graph comparison tolerance.


def numbers(values, length):
    try:
        return (isinstance(values, list) and len(values) == length
                and all(type(value) in (int, float) and math.isfinite(value) for value in values))
    except OverflowError:
        return False


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate evidence key: {key}')
        result[key] = value
    return result


def text(value):
    return isinstance(value, str) and bool(value.strip())


def waypoint_evidence(path):
    if path is None:
        return {}, None
    record = json.loads(path.read_text(), object_pairs_hook=unique_object)
    if (not isinstance(record, dict) or record.get('frame') != 'map'
            or not isinstance(record.get('waypoints'), dict)):
        raise ValueError('evidence requires frame=map and a waypoints object')
    return record['waypoints'], record.get('scene_to_map')


def read_graph(path):
    import yaml

    vertices = {}
    levels = yaml.safe_load(path.read_text())['levels']
    for level in levels.values():
        for vertex in level['vertices']:
            name = vertex[2]['name']
            if not text(name) or name in vertices or not numbers(vertex[:2], 2):
                raise ValueError('graph waypoint names must be unique and coordinates finite')
            vertices[name] = vertex[:2]
    if not set(REQUIRED_WAYPOINTS).issubset(vertices):
        raise ValueError('graph must contain charge_A and charge_B')
    return vertices


def free_cells(path, points):
    """Project map-frame meters into a trinary Nav2 occupancy image."""
    import yaml
    from PIL import Image

    metadata = yaml.safe_load(path.read_text())
    origin = metadata['origin']
    resolution = metadata['resolution']
    free, occupied = metadata['free_thresh'], metadata['occupied_thresh']
    negate = metadata['negate']
    if (not numbers(origin, 3) or not numbers([resolution, free, occupied], 3)
            or resolution <= 0 or not 0 <= free < occupied <= 1 or negate not in (0, 1)
            or metadata.get('mode', 'trinary') != 'trinary'):
        raise ValueError('unsupported or malformed Nav2 trinary map metadata')
    with Image.open(path.parent / metadata['image']) as image:
        occupancy = image.convert('RGBA')
    cos, sin = math.cos(origin[2]), math.sin(origin[2])
    cells = {}
    for name, (x, y) in points.items():
        dx, dy = x - origin[0], y - origin[1]
        col = math.floor((cos * dx + sin * dy) / resolution)
        row = occupancy.height - 1 - math.floor((-sin * dx + cos * dy) / resolution)
        if 0 <= col < occupancy.width and 0 <= row < occupancy.height:
            r, g, b, alpha = occupancy.getpixel((col, row))
            light = (r + g + b) / 765
            if alpha == 255 and (light if negate else 1 - light) < free:
                cells[name] = [col, row]
    return cells


def check_waypoints(map_path, graph_path, evidence_path):
    """Validate recorded measurements and report any missing input as a blocker."""
    import yaml

    blockers = []
    cells = {}
    input_errors = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
                    OverflowError, yaml.YAMLError)
    try:
        records, transform = waypoint_evidence(evidence_path)
    except input_errors as error:
        blockers.append(f'waypoint_evidence_invalid: {error}')
        records, transform = {}, None

    reviewed_transform = (isinstance(transform, dict) and numbers(transform.get('xy_yaw'), 3)
                          and text(transform.get('source')) and text(transform.get('reviewer')))
    if not reviewed_transform:
        blockers.append('scene_to_map_review_missing')
    try:
        vertices = read_graph(graph_path) if graph_path else {}
    except input_errors as error:
        blockers.append(f'graph_invalid: {error}')
        vertices = {}
    if graph_path is None:
        blockers.append('graph_missing')

    points = {}
    for name in dict.fromkeys((*REQUIRED_WAYPOINTS, *vertices)):
        record = records.get(name)
        if (not isinstance(record, dict) or not text(record.get('source'))
                or not numbers(record.get('scene_xy'), 2) or not numbers(record.get('map_xy_yaw'), 3)):
            blockers.append(f'{name}_measurement_missing')
            continue
        points[name] = record['map_xy_yaw'][:2]
        if reviewed_transform:
            dx, dy, yaw = transform['xy_yaw']
            x, y = record['scene_xy']
            mapped = (dx + math.cos(yaw) * x - math.sin(yaw) * y,
                      dy + math.sin(yaw) * x + math.cos(yaw) * y)
            if not math.dist(mapped, points[name]) <= ALIGNMENT_TOL_M:
                blockers.append(f'{name}_scene_map_mismatch')
        if name in vertices and math.dist(vertices[name], points[name]) > ALIGNMENT_TOL_M:
            blockers.append(f'{name}_graph_map_mismatch')

    if map_path is None:
        blockers.append('shop_map_missing')
    else:
        try:
            positions = {(kind, name): point
                         for kind, group in (('measurement', points), ('graph', vertices))
                         for name, point in group.items()}
            projected = free_cells(map_path, positions)
            cells = {name: cell for (kind, name), cell in projected.items() if kind == 'measurement'}
            graph_cells = {name: cell for (kind, name), cell in projected.items() if kind == 'graph'}
            blockers.extend(f'{name}_measurement_not_free' for name in points if name not in cells)
            blockers.extend(f'{name}_graph_not_free' for name in vertices if name not in graph_cells)
            for label, positions in (('measurements', cells), ('graph_waypoints', graph_cells)):
                if (set(REQUIRED_WAYPOINTS).issubset(positions)
                        and positions['charge_A'] == positions['charge_B']):
                    blockers.append(f'charge_{label}_share_map_cell')
        except input_errors as error:
            blockers.append(f'shop_map_invalid: {error}')
    return {'blockers': blockers, 'image_cells_top_left': cells}


def preflight_result(sample, waypoints):
    blockers = list(waypoints['blockers'])
    if sample is None:
        blockers.append('live_observation_missing')
    else:
        blockers.extend(sample['sensor_blockers'])
        if not sample['frame_chain_observed']:
            blockers.append('map_odom_base_link_unverified')
        if not sample['amcl_initialized']:
            blockers.append('amcl_initialization_unverified')
        if not sample['stationary_sample']:
            blockers.append('stationary_pose_unverified')
        for name in LIFECYCLE:
            if sample['nav2_lifecycle'].get(name) != 'active':
                blockers.append(f'nav2_{name}_not_active')
        if sample['move_to_available'] is not True:
            blockers.append('move_to_server_unavailable')
    return {'verdict': 'BLOCKED' if blockers else 'PASS',
            'blockers': blockers, 'waypoints': waypoints, 'live': sample}
