"""장비가 잠근 구역 → RMF lane close/open (계획 입력일 뿐, 장비 승인 근거가 아니다).

승인과 진입 차단은 관제 reservations 가 맡는다. 여기서는 RMF 가 닫힌 lane 으로 계획하지 않게만 한다.
L2 tools/l2/lanes.py (c1947fd) 의 '마지막 holder 가 풀 때만 연다' 규칙을 구역 잠금 스냅샷에 적용했다.
"""


class ZoneLanes:
    def __init__(self, mapping, lane_count, close, open_):
        self.zones = {zone: frozenset(ids) for zone, ids in (mapping or {}).items()}
        if not self.zones or any(not ids or any(type(i) is not int or not 0 <= i < lane_count for i in ids)
                                 for ids in self.zones.values()):
            raise ValueError('invalid zone lane mapping')
        self.close, self.open, self.closed = close, open_, frozenset()

    def apply(self, locked):
        """locked: 지금 잠긴 구역 id 들 (전체 스냅샷). → 닫혀 있어야 하는 lane."""
        wanted = frozenset().union(*(self.zones.get(z, frozenset()) for z in locked))
        if wanted - self.closed:
            self.close(sorted(wanted - self.closed))
        if self.closed - wanted:
            self.open(sorted(self.closed - wanted))
        self.closed = wanted
        return sorted(wanted)
