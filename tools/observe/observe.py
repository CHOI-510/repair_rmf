import json, math, time, numpy as np, rclpy
from rclpy.time import Time
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from rmf_fleet_msgs.msg import FleetState
from geometry_msgs.msg import Twist
from action_msgs.msg import GoalStatusArray
from sensor_msgs.msg import LaserScan
from tf2_msgs.msg import TFMessage
from tf2_ros import Buffer
rclpy.init(); n = rclpy.create_node('rmf_observer')
latched = QoSProfile(depth=100, durability=DurabilityPolicy.TRANSIENT_LOCAL)
buf = Buffer(); fleet = []; cmd = []; goals = []; scans = []
def tf(static):
    def cb(m):
        for t in m.transforms: (buf.set_transform_static if static else buf.set_transform)(t, 'o')
    return cb
def on_fleet(m):
    for r in m.robots:
        l = r.location
        fleet.append((time.time(), r.name, l.x, l.y, l.yaw, l.level_name, l.t.sec + l.t.nanosec*1e-9, m.name))
n.create_subscription(FleetState, '/fleet_states', on_fleet, 10)
n.create_subscription(Twist, '/robot1/cmd_vel', cmd.append, 10)
n.create_subscription(GoalStatusArray, '/robot1/move_to/_action/status', lambda m: goals.extend(m.status_list), latched)
n.create_subscription(TFMessage, '/robot1/tf', tf(False), 100)
n.create_subscription(TFMessage, '/robot1/tf_static', tf(True), latched)
n.create_subscription(LaserScan, '/robot1/scan', lambda m: scans.append(m), qos_profile_sensor_data)
end = time.monotonic() + 20
while time.monotonic() < end: rclpy.spin_once(n, timeout_sec=0.05)
out = {'fleet_msgs': len(fleet), 'cmd_vel_msgs': len(cmd), 'move_to_goals': len(goals)}
if fleet:
    f, last = fleet[0], fleet[-1]
    out.update(fleet=last[7], robot=last[1], level=last[5], x=round(last[2],4), y=round(last[3],4), yaw=round(last[4],4), location_t_advance_s=round(last[6]-f[6],2))
# scan - map 정합
def mat(t):
    q, p = t.transform.rotation, t.transform.translation
    return p.x, p.y, math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))
try:
    s = scans[-1]
    x, y, yaw = mat(buf.lookup_transform('map', s.header.frame_id, Time()))
    r = np.array(s.ranges); a = s.angle_min + np.arange(len(r))*s.angle_increment
    ok = np.isfinite(r) & (r >= s.range_min) & (r <= 20.0); r, a = r[ok], a[ok]
    raw = open('/coop/repair_navigation/maps/shop.pgm','rb').read()
    parts = raw.split(None, 4) if b'#' not in raw[:100] else None
    if parts is None:
        lines = [l for l in raw[:200].split(b'\n') if not l.startswith(b'#')]
        w, h = map(int, lines[1].split()); data = raw[-w*h:]
    else:
        w, h = int(parts[1]), int(parts[2]); data = raw[-w*h:]
    img = np.frombuffer(data, np.uint8).reshape(h, w)[::-1]
    occ = img < 90
    def score(dx, dy, dth, k):
        px = x+dx + r*np.cos(yaw+dth+a); py = y+dy + r*np.sin(yaw+dth+a)
        i = ((px+21.0)/0.05).astype(int); j = ((py+13.0)/0.05).astype(int)
        inside = (i>=k)&(j>=k)&(i<w-k)&(j<h-k); hit = 0
        for ii, jj in zip(i[inside], j[inside]): hit += occ[jj-k:jj+k+1, ii-k:ii+k+1].any()
        return round(float(hit)/len(r), 3)
    out['scan_map'] = {'points': int(len(r)), 'within_0.10m': score(0,0,0,2), 'shift_x_0.3m': score(.3,0,0,2), 'shift_y_0.3m': score(0,.3,0,2), 'rot_3deg': score(0,0,math.radians(3),2), 'frame': s.header.frame_id}
    out['tf_map_base_link'] = [round(v,4) for v in mat(buf.lookup_transform('map','base_link',Time()))]
except Exception as e:
    out['scan_map'] = str(e)
print(json.dumps(out)); open('/out/observe.json','w').write(json.dumps(out, indent=1))
rclpy.shutdown()
