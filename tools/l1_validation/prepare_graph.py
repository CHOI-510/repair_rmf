#!/usr/bin/env python3
"""Build/check a two-waypoint graph from measured map-frame points only."""
import argparse
import json
import math
from pathlib import Path

import yaml
from PIL import Image


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def numbers(values, length):
    return (isinstance(values, list) and len(values) == length
            and all(type(value) in (int, float) and math.isfinite(value) for value in values))


def map_cells(map_path, measured):
    """Return free raster cells for independently measured map-frame points."""
    if (not isinstance(measured, dict) or not measured
            or any(not name.strip() or not numbers(point, 2)
                   for name, point in measured.items())):
        raise ValueError('measurements must contain named finite [x, y] pairs')
    metadata = yaml.safe_load(map_path.read_text())
    origin = metadata['origin']
    resolution = metadata['resolution']
    free = metadata['free_thresh']
    occupied = metadata['occupied_thresh']
    negate = metadata['negate']
    if (not numbers(origin, 3) or not numbers([resolution, free, occupied], 3)
            or resolution <= 0 or not 0 <= free < occupied <= 1 or negate not in (0, 1)
            or metadata.get('mode', 'trinary') != 'trinary'):
        raise ValueError('unsupported or malformed Nav2 trinary map metadata')
    image_path = map_path.parent / metadata['image']
    with Image.open(image_path) as image:
        occupancy = image.convert('RGBA')
    cos, sin = math.cos(origin[2]), math.sin(origin[2])
    cells = {}
    for name, (x, y) in measured.items():
        dx, dy = x - origin[0], y - origin[1]
        col = math.floor((cos * dx + sin * dy) / resolution)
        row = occupancy.height - 1 - math.floor((-sin * dx + cos * dy) / resolution)
        if not (0 <= col < occupancy.width and 0 <= row < occupancy.height):
            raise ValueError(f'{name} is outside the map image')
        r, g, b, alpha = occupancy.getpixel((col, row))
        light = (r + g + b) / 765
        probability = light if negate else 1 - light
        if alpha != 255 or probability >= free:
            raise ValueError(f'{name} is on an occupied or unknown map cell')
        cells[name] = (col, row)
    return cells


def prepare(map_path, measured, destination):
    if not destination.strip() or destination == 'charge_A':
        raise ValueError('a distinct named destination is required')
    names = ('charge_A', destination)
    if not isinstance(measured, dict) or set(measured) != set(names):
        raise ValueError('measured.json must contain exactly charge_A and the measured destination')
    points = [measured[name] for name in names]
    if not all(numbers(point, 2) for point in points):
        raise ValueError('each measurement must be a finite [x, y] pair in map frame')
    if math.dist(*points) < 0.2:
        raise ValueError('waypoints must be at least 0.2 m apart for the stable motion judge')

    cells = map_cells(map_path, measured)
    if cells[names[0]] == cells[names[1]]:
        raise ValueError('waypoints resolve to the same map cell')
    return {
        'building_name': 'repair_isaac_robot1',
        'doors': {},
        'levels': {'L1': {
            'vertices': [
                [*points[0], {'name': 'charge_A', 'is_charger': True}],
                [*points[1], {'name': destination}],
            ],
            'lanes': [[0, 1, {}], [1, 0, {}]],
        }},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--map', type=Path, required=True)
    parser.add_argument('--measured', type=Path, required=True)
    parser.add_argument('--destination')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--inspect', action='store_true',
                      help='inspect existing measurements without generating or approving a graph')
    mode.add_argument('--write', type=Path)
    mode.add_argument('--check', type=Path)
    parser.add_argument('--reviewed-route', action='store_true',
                        help='operator has verified both directions and robot clearance in the actual scene')
    args = parser.parse_args()
    try:
        measured = json.loads(args.measured.read_text(), object_pairs_hook=unique_object)
        if args.inspect:
            print(json.dumps({'image_cells_top_left': map_cells(args.map, measured),
                              'graph_authorized': False}))
            return
        if args.destination is None:
            raise ValueError('--destination is required to write or check a graph')
        expected = prepare(args.map, measured, args.destination)
        if args.write:
            if not args.reviewed_route:
                raise ValueError('explicit route review is required before graph generation')
            with args.write.open('x') as output:
                yaml.safe_dump(expected, output, sort_keys=False)
        elif yaml.safe_load(args.check.read_text()) != expected:
            raise ValueError('graph differs from the measured two-waypoint contract')
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        parser.exit(1, f'BLOCKED: {error}\n')
    print('PASS: static map endpoints and graph contract. Verify live preflight and reservations separately.')


if __name__ == '__main__':
    main()
