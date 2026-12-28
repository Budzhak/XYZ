# -*- coding: utf-8 -*-
"""Чистая проверка габаритов и контуров семейства db без Revit."""
import math
import unittest

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
from xyz_roof.frame_solids import parts, MIN_HEIGHT


def cross(u, v):
    return tuple(u[i-2]*v[i-1]-v[i-2]*u[i-1] for i in range(3))


def bounds(p):
    _, _, origin, u, v, polygon, depth = p
    w = cross(u, v)
    coords = [tuple(o+x*a+y*b+z*c for o,a,b,c in zip(origin,u,v,w))
              for x,y in polygon for z in (0.,depth)]
    return [(min(axis), max(axis)) for axis in zip(*coords)]


def side(a, b, p):
    s = (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
    return 0 if abs(s)<1e-8 else (1 if s>0 else -1)


class FrameSolidsTest(unittest.TestCase):
    def test_sizes(self):
        for l,b,h in ((480.,398.9,275.),(940.,775.,700.),(3000.,775.,700.),
                      (2420.,875.,740.5),(5960.,5950.,6075.4)):
            for n in (2,3,4):
                geo=parts(l,b,h,n)
                self.assertEqual(len([p for p in geo if p[0]=='post']),4)
                self.assertEqual(len([p for p in geo if p[0]=='long']),2)
                self.assertEqual(len([p for p in geo if p[0]=='cross']),n)
                self.assertEqual(set(p[1] for p in geo),{'red','black','steel'})
                expected=[('long',l+40,41,41,l/2,y,h-68) for y in (0,-b)]
                expected += [('cross',41,b+50,41,55+i*(l-110)/(n-1),-b/2,h-27) for i in range(n)]
                expected += [('post',41,41,h-75.4,x,y,(h+75.4)/2)
                             for x in (0,l) for y in (41,-b-41)]
                expected += [('foot',480,480,9,x,y,4.5)
                             for x in (0,l) for y in (40.55,-b-40.55)]
                for p in geo:
                    bb=bounds(p)
                    self.assertGreaterEqual(bb[2][0],-1e-7)
                    self.assertLessEqual(bb[2][1],h+1e-7)
                    if p[0] in ('long','cross','post') or (p[0]=='foot' and p[2][2]==0 and p[6]==9.):
                        vals=[hi-lo for lo,hi in bb]+[(lo+hi)/2 for lo,hi in bb]
                        found=next((e for e in expected if e[0]==p[0] and
                                    max(abs(a-v) for a,v in zip(e[1:],vals))<1e-6),None)
                        self.assertTrue(found,(p[0],vals))
                        expected.remove(found)
                self.assertEqual(expected,[])

    def test_contours(self):
        for role,material,origin,u,v,p,depth in parts(480,399,275,4):
            self.assertAlmostEqual(sum(q*q for q in u),1.)
            self.assertAlmostEqual(sum(q*q for q in v),1.)
            self.assertAlmostEqual(sum(a*b for a,b in zip(u,v)),0.)
            self.assertGreater(depth,1.)
            edges=list(zip(p,p[1:]+p[:1]))
            self.assertGreater(sum(a[0]*b[1]-a[1]*b[0] for a,b in edges),0.)
            for i,(a,b) in enumerate(edges):
                self.assertGreater(math.hypot(a[0]-b[0],a[1]-b[1]),1.)
                for j,(c,d) in enumerate(edges[:max(i-1,0)]):
                    if i==len(edges)-1 and j==0:
                        continue
                    if any(min(a[k],b[k])>max(c[k],d[k]) or max(a[k],b[k])<min(c[k],d[k]) for k in (0,1)):
                        continue
                    self.assertTrue(side(a,b,c)*side(a,b,d)>0 or side(c,d,a)*side(c,d,b)>0)

    def test_unsupported(self):
        for n in (2,3,4):
            self.assertRaises(ValueError,parts,480.,399.,MIN_HEIGHT-0.01,n)
        for args in ((479,500,700,2),(500,398,700,3),(500,500,700,5),
                     (5961,500,700,3),(500,5951,700,4),(500,500,6076,3)):
            self.assertRaises(ValueError,parts,*args)


if __name__ == '__main__':
    unittest.main()
