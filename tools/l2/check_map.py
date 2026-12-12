"""Screen configured waypoints and explicit candidate lanes against a Nav2 map."""
import argparse
import json
import math
from pathlib import Path

import yaml
from PIL import Image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('map_yaml', type=Path)
    parser.add_argument('locations_yaml', type=Path)
    parser.add_argument('--lanes', type=Path, help='YAML list of [start, end] names')
    parser.add_argument('--radius', type=float, default=0.67)
    args = parser.parse_args()
    if not math.isfinite(args.radius) or args.radius <= 0:
        parser.error('radius must be positive and finite')
    config = yaml.safe_load(args.map_yaml.read_text())
    if config.get('mode', 'trinary') != 'trinary':
        parser.error('expected a trinary map')
    locations = yaml.safe_load(args.locations_yaml.read_text())
    points = {key: (p['x'], p['y']) for key, p in locations['locations'].items()}
    lanes = yaml.safe_load(args.lanes.read_text()) if args.lanes else []
    resolution = config['resolution']
    ox, oy, yaw = config['origin']
    c, s = math.cos(yaw), math.sin(yaw)
    with Image.open(args.map_yaml.parent / config['image']) as source:
        raster = source.convert('L')
    pixels = raster.load()
    # Half-cell diagonal covers cell extent; half-step covers between samples.
    padding = args.radius + resolution / math.sqrt(2) + resolution / 4

    def free(x, y):
        dx, dy = x - ox, y - oy
        u, v = (c * dx + s * dy) / resolution, (-s * dx + c * dy) / resolution
        radius = padding / resolution
        for i in range(math.floor(u - radius), math.ceil(u + radius)):
            for j in range(math.floor(v - radius), math.ceil(v + radius)):
                if math.hypot(i + 0.5 - u, j + 0.5 - v) > radius:
                    continue
                if not (0 <= i < raster.width and 0 <= j < raster.height):
                    return False
                gray = pixels[i, raster.height - 1 - j] / 255
                occupancy = gray if config.get('negate', 0) else 1 - gray
                if occupancy >= config['free_thresh']:
                    return False
        return True

    waypoint_results = {key: {'xy': xy, 'map_clear': free(*xy)} for key, xy in points.items()}
    results = []
    reachable = {key: set() for key in points}
    zones = locations.get('zones', {})
    for a, b in lanes:
        start, end = points[a], points[b]
        count = max(1, math.ceil(math.dist(start, end) / (resolution / 2)))
        samples = [(start[0] + (end[0] - start[0]) * k / count,
                    start[1] + (end[1] - start[1]) * k / count) for k in range(count + 1)]
        clear = all(free(*point) for point in samples)
        intersections = []
        for name, zone in zones.items():
            if 'rect' not in zone:
                continue
            xmin, ymin, xmax, ymax = zone['rect']
            margin = args.radius + resolution / 4
            if any(xmin - margin <= x <= xmax + margin and ymin - margin <= y <= ymax + margin
                   for x, y in samples):
                intersections.append(name)
        results.append({'start': a, 'end': b, 'map_clear': clear, 'zones': intersections})
        if clear:
            reachable[a].add(b)
    reachability = {}
    for start in points:
        visited, pending = set(), [start]
        while pending:
            name = pending.pop()
            if name not in visited:
                visited.add(name)
                pending.extend(reachable[name] - visited)
        reachability[start] = sorted(visited - {start})
    print(json.dumps({'data_kind': 'static_candidate', 'waypoints': waypoint_results,
                      'lanes': results, 'directed_reachability': reachability,
                      'zones_without_geometry': [name for name, zone in zones.items()
                                                 if 'rect' not in zone]}, indent=2))


if __name__ == '__main__':
    main()
