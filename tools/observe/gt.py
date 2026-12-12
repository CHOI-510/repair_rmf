from pxr import Usd, UsdGeom, Gf
import math, sys
s = Usd.Stage.Open(sys.argv[1])
c = UsdGeom.XformCache()
for p in ['/World/robot1', '/World/robot1/base_link']:
    prim = s.GetPrimAtPath(p)
    if not prim: print(p, 'missing'); continue
    m = c.GetLocalToWorldTransform(prim)
    t = m.ExtractTranslation(); x = m.TransformDir(Gf.Vec3d(1,0,0))
    print(p, round(t[0],4), round(t[1],4), round(t[2],4), 'yaw', round(math.atan2(x[1],x[0]),4))
