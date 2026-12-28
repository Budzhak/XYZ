# -*- coding: utf-8 -*-
import collections,json,os,sys,unittest,math
from pathlib import Path
import sys
DATA = Path(__file__).resolve().parents[1] / 'lib' / 'xyz_roof'
if str(DATA.parent) not in sys.path:
    sys.path.insert(0, str(DATA.parent))
from xyz_roof import hardware as hw

def load(file):
    return json.loads((DATA/file).read_text('utf-8'))

class TestHardware(unittest.TestCase):
    def setUp(self):
        self.cards=load('h.json')['cards']
        self.mesh=load('nodes/parts.json')
        self.mesh.update(load('preview.json'))

    def test_bill(self):
        self.assertEqual(len(self.cards),7)
        for c in self.cards:
            n=c['supports']
            pts=list(hw.hardware(c['length'],c['width'],n//2,c))
            with self.subTest(card=c['code']):
                wanted=collections.Counter()
                for p in c['parts']:
                    if p['sku'] in ('09386004','09369002',hw.SMALL,hw.LARGE,'09381003','09376002'):continue
                    wanted[p['sku']]+=p['qty']
                if c['code']=='РКТ 2015-1900':
                    self.assertEqual(wanted.pop('09380004'),n)
                    wanted[hw.BOLT]-=3*n
                self.assertEqual(collections.Counter(hw.CODES.get(k,k) for k,*v in pts),wanted)
                self.assertEqual(len(set(pts)),len(pts))
                self.assertTrue(all(k in self.mesh and all(map(math.isfinite,v)) for k,*v in pts))
                for key in set(t[0] for t in pts):
                    sides=collections.Counter(1 if y>0 else -1 for k,x,y,z,r in pts if k==key)
                    self.assertEqual(sides[1],sides[-1])
    def test_assets(self):
        for k,*_ in hw.example41():self.assertIn(k,self.mesh)
        for ref in ('nodes/parts.json','nodes/parts62.json','nodes/fasteners.json','preview.json'):
            for k,(dims,vs,ids) in load(ref).items():
                self.assertTrue(vs and ids and len(ids)%3==0,k)
                self.assertTrue(min(ids)>=0 and max(ids)<len(vs),k)
                self.assertTrue(all(len(v)==3 and all(map(math.isfinite,v)) for v in vs),k)
        sheets=load('nodes/sheets.json')
        self.assertEqual(len(sheets),16)
        self.assertIn(('roof',9),[(s['source'],s['page']) for s in sheets])
        for s in sheets:
            self.assertRegex(s['url'],r'^https://(?:termoclip\.ru|termoclip-rus\.ru)/[A-Za-z0-9_./-]+\.pdf#page=[0-9]+$')
    def test_unknown_profile(self):
        with self.assertRaises(ValueError):hw.profile({'parts':[{'sku':hw.SMALL},{'sku':hw.LARGE}]})
if __name__=="__main__":unittest.main()
