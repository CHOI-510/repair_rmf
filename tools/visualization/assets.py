"""Load existing ROS map and RMF nav graph without modifying either."""
import math
import struct
import zlib

import yaml


def load_map(path):
    config = yaml.safe_load(path.read_text())
    data = (path.parent / config["image"]).read_bytes()
    offset = 0

    def token():
        nonlocal offset
        while data[offset:offset + 1].isspace() or data[offset:offset + 1] == b"#":
            if data[offset] == 35:
                offset = data.index(b"\n", offset)
            offset += 1
        start = offset
        while data[offset:offset + 1] and not data[offset:offset + 1].isspace():
            offset += 1
        return data[start:offset]

    if token() != b"P5":
        raise ValueError("map image must be binary PGM")
    width, height, maximum = int(token()), int(token()), int(token())
    pixels = data[offset + 1:]
    resolution = float(config["resolution"])
    origin = list(map(float, config["origin"]))
    if (width <= 0 or height <= 0 or len(pixels) != width * height or maximum != 255
            or len(origin) != 3 or not all(map(math.isfinite, origin))
            or not math.isfinite(resolution) or resolution <= 0):
        raise ValueError("invalid map dimensions, origin, resolution or PGM samples")

    def chunk(name, payload):
        return struct.pack(">I", len(payload)) + name + payload + struct.pack(
            ">I", zlib.crc32(name + payload)
        )

    rows = b"".join(b"\0" + pixels[i:i + width] for i in range(0, len(pixels), width))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 0, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return {"width": width, "height": height, "origin": origin, "resolution": resolution}, png


def load_graph(path):
    graph = yaml.safe_load(path.read_text())
    levels = {}
    next_lane = 0
    for name, level in graph["levels"].items():
        vertices = [
            {"x": x, "y": y, "name": options.get("name") or str(index)}
            for index, (x, y, options) in enumerate(level["vertices"])
        ]
        lanes = []
        for start, end, options in level["lanes"]:
            if not (0 <= start < len(vertices) and 0 <= end < len(vertices)):
                raise ValueError(f"invalid lane endpoints on {name}")
            lanes.append({"id": next_lane, "start": start, "end": end,
                          "label": options.get("viz_label")})
            next_lane += 1
        levels[name] = {"vertices": vertices, "lanes": lanes}
    return {"name": graph["building_name"], "levels": levels}
