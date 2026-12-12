"""RMF fleet 의 footprint 는 Nav2 footprint 의 외접 반경보다 작으면 안 된다."""
import math
from pathlib import Path

import yaml

NAV2_CORNER = (0.52, 0.42)   # 협동3 nav2_params.yaml 의 footprint 꼭짓점


def test_footprint_covers_nav2_footprint():
    path = Path(__file__).resolve().parents[1] / 'config/fake.fleet.yaml'
    profile = yaml.safe_load(path.read_text())['rmf_fleet']['profile']
    assert profile['footprint'] >= math.hypot(*NAV2_CORNER)
    assert profile['vicinity'] >= profile['footprint']
