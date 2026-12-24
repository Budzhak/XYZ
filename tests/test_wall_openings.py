# -*- coding: utf-8 -*-
"""Geometry tests without Revit, in project millimetres."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import xyz_wall_math as G


def quad(a, b, c, d):
    return [(a, b, c), (c, d, a)]


def wall(y):
    return quad((-3000, y, 0), (3000, y, 0), (3000, y, 4500), (-3000, y, 4500))


def slab(z, end=3000, slope=0):
    return quad((-3000,-1500,z-3000*slope), (end,-1500,z+end*slope),
                (end,1500,z+end*slope), (-3000,1500,z-3000*slope))


def service(x=0, z=2000, w=200, h=150, dx=0, dz=0, eid=1, is_round=False):
    section = dict(x=(1,0,0), y=(0,0,1), w=w, h=h, round=is_round)
    return dict(id=eid, start=(x,-100,z), end=(x+dx,100,z+dz), ends=[section,section],
                systems=['P' + str(eid)], label='duct')


def request(run, slabs=(), pad=75, **kw):
    hit, = G.through(G.wall_sides(wall(-60)+wall(60)),run['start'],run['end'])
    r = G.envelope(run, hit)
    r.update(wall_id=100, link_id=20)
    return G.dimension(r, pad, slabs, dict(G.DEFAULTS, **kw))


class WallOpeningTests(unittest.TestCase):
    def area(self, *runs):
        passages = []
        for run in runs:
            hit, = G.through(G.wall_sides(wall(-60)+wall(60)),run['start'],run['end'])
            passages.append(dict(G.envelope(run, hit), wall_id=100, link_id=20, kind='duct'))
        return dict(passages=passages, slabs=[], existing=[], project='Test', margin=1000.,
                    warnings=[], stats={})

    def test_repeated_settings_preserve_original_area(self):
        area = self.area(service(w=100,h=100,is_round=True))
        for mode in (True,False,True,False):
            row, = G.calculate(area,dict(round=mode))['rows']
            self.assertEqual(row['round'],mode)
        self.assertEqual(G.calculate(area,dict(duct=None))['rows'],[])
        self.assertNotIn('status',area['passages'][0])
        self.assertEqual(G.calculate(area,dict(duct=20))['rows'][0]['width'],140)
        with self.assertRaises(ValueError):
            G.calculate(area,dict(duct=2000))
        self.assertEqual(G.calculate(self.area())['rows'],[])

    def test_recalculate_merge_duplicates_and_conflicts(self):
        area = self.area(service(),service(x=400,eid=2))
        self.assertEqual(len(G.calculate(area,dict(web=50))['rows']),1)
        self.assertEqual(len(G.calculate(area)['rows']),2)
        area['existing'] = [(4,(0,0,1800),400,400,1800,120,(1,0,0),None)]
        self.assertEqual([r['status'] for r in G.calculate(area)['rows']],['update','new'])
        area['slabs'] = [dict(source=0,id=45,tris=slab(1900)+slab(2090))]
        self.assertTrue(G.calculate(area,dict(all_slabs=False))['foreign'])
        self.assertFalse(G.calculate(area,dict(all_slabs=True))['foreign'])
        self.assertEqual(area['warnings'],[])

    @staticmethod
    def old(eid,x=0,w=350,h=300,z=1850,d=120,diam=None):
        return (eid,(x,0,z+h/2 if diam else z),w,h,z,d,(1,0,0),diam)

    def test_identical_and_change_clearance(self):
        area=self.area(service())
        area['existing']=[self.old(10)]
        self.assertEqual(G.calculate(area)['rows'][0]['status'],'exists')
        for pad in (50,100):
            row,=G.calculate(area,dict(duct=pad))['rows']
            self.assertEqual((row['status'],row['existing_id'],row['width']),('update',10,200+2*pad))
        for old in [self.old(10,w=200),self.old(10,x=50),self.old(10,z=1840),self.old(10,d=150)]:
            area['existing']=[old]
            self.assertEqual(G.calculate(area)['rows'][0]['status'],'update')

    def test_clipped_to_slab_is_stable_and_conflict_is_never_overridden(self):
        area=self.area(service())
        area['slabs']=[slab(2100)]
        area['existing']=[self.old(1,h=250)]
        self.assertEqual(G.calculate(area)['rows'][0]['status'],'exists')
        area['slabs']=[slab(2050)]
        self.assertEqual(G.calculate(area)['rows'][0]['status'],'review')

    def test_free_leader_preserves_manual_end_inside_new_outline(self):
        row=request(service())
        self.assertEqual(G.leader_target(row,(37,22,10)),(37,22,10))
        self.assertEqual(G.leader_target(row,(-200,22,10)),(-174,22,10))

    def test_copied_binding_never_deletes_an_unrelated_opening(self):
        area=self.area(service())
        area['existing']=[self.old(10,w=400),self.old(11,x=600)]
        area['origins']={10:[20,100,[1]],11:[20,100,[1]]}
        row,=G.calculate(area)['rows']
        self.assertEqual(row['status'],'conflict')

    def test_existing_two_and_new_middle_then_idempotent(self):
        area=self.area(service(x=-300,eid=1),service(x=300,eid=2),service(eid=3))
        area['existing']=[self.old(55,x=300),self.old(12,x=-300)]
        row,=G.calculate(area)['rows']
        self.assertEqual((row['status'],row['existing_id'],row['absorb'],row['width']),
                         ('update',12,[55],950))
        area['existing']=[self.old(12,w=950)]
        area['origins']={12:[20,100,[1,2,3]]}
        self.assertEqual(G.calculate(area)['rows'][0]['status'],'exists')

    def test_web_can_join_previously_existing_openings(self):
        area=self.area(service(),service(x=400,eid=2))
        area['existing']=[self.old(7),self.old(8,x=400)]
        self.assertEqual([r['status'] for r in G.calculate(area)['rows']],['exists','exists'])
        row,=G.calculate(area,dict(web=50))['rows']
        self.assertEqual((row['existing_id'],row['absorb']),(7,[8]))
        area['locked']={8:'hidden'}
        row,=G.calculate(area,dict(web=50))['rows']
        self.assertEqual((row['status'],row['note']),('conflict','hidden'))

    def test_old_kept_if_outside_frame_or_shared(self):
        self.assertTrue(G.in_frame(self.old(9),((175,60),(-175,-60))))
        self.assertFalse(G.in_frame(self.old(9),((-175,-60),(174,60))))
        area=self.area(service(),service(x=450,eid=2))
        area['existing']=[self.old(3,x=220,w=700)]
        self.assertEqual([r['status'] for r in G.calculate(area)['rows']],['conflict','conflict'])
        area['existing']=[self.old(3,x=5000)]
        self.assertEqual([r['status'] for r in G.calculate(area)['rows']],['new','new'])

    def test_saved_origin_moves_without_overlap_and_protects_other_networks(self):
        area=self.area(service(x=900))
        area['existing']=[self.old(20)]
        area['origins']={20:[20,100,[1]]}
        row,=G.calculate(area)['rows']
        self.assertEqual((row['status'],row['existing_id'],row['center'][0]),('update',20,900))
        area['origins'][20][2].append(99)
        self.assertEqual(G.calculate(area)['rows'][0]['status'],'conflict')
        area['origins']={20:[21,100,[1]]}
        self.assertEqual(G.calculate(area)['rows'][0]['status'],'new')

    def test_shape_change_with_same_bounds(self):
        area=self.area(service(w=150,h=150,is_round=True))
        area['existing']=[self.old(17,w=300,diam=300)]
        self.assertEqual(G.calculate(area)['rows'][0]['status'],'update')
        self.assertEqual(G.calculate(area,dict(round=True))['rows'][0]['status'],'exists')

    def test_outside_and_tangent_and_short(self):
        faces = G.wall_sides(wall(-60)+wall(60))
        for a,b in [((3100,-100,20),(3100,100,20)), ((0,0,300),(200,0,300)),
                    ((0,-100,300),(0,20,300)), ((100,-100,4900),(100,200,4900))]:
            self.assertEqual(list(G.through(faces, a,b)), [])

    def test_wall_end_faces_rejected(self):
        ends = []
        for x in (-3000,3000):
            ends.extend(quad((x,-60,0),(x,60,0),(x,60,4500),(x,-60,4500)))
        self.assertEqual(list(G.through(G.wall_sides(wall(-60)+wall(60)+ends),
                                        (-3100,0,1500),(3100,0,1500))), [])

    def test_only_bare_service_sets_the_opening(self):
        for run, gap, dims in [(service(),75,(350,300)), (service(w=100,h=100,is_round=True),50,(200,200))]:
            ref = request(run,pad=gap,round=True)
            self.assertEqual((ref['width'],ref['height']),dims)
            for thickness in (0,10,75,120):
                self.assertEqual(request(dict(run,insulation=thickness),pad=gap,round=True),ref)

    def test_e02_duct_1603985_stops_at_wall_top_then_is_unchanged(self):
        area=self.area(service())
        area['passages'][0]['raw']=(-100.,100.,8850.483147945,9000.483147945)
        top=9000.000068665
        area['passages'][0]['zlim']=(4750.,top)
        opt=dict(duct=50.,step=50.,web=100.,round=True)
        row,=G.calculate(area,opt)['rows']
        self.assertEqual((row['status'],row['top'],row['width'],row['cut']),('new',top,300.,0.))
        self.assertAlmostEqual(row['wall_edge_delta'],0.48307928)
        self.assertAlmostEqual(row['height'],199.51692072)
        area['existing']=[self.old(10,w=300.,h=row['height'],z=row['bottom'])]
        self.assertEqual(G.calculate(area,opt)['rows'][0]['status'],'exists')

    def test_single_wall_edge_choice_for_e02_elbow_and_repeat(self):
        area=self.area(service(eid=13106535))
        area['passages'][0].update(raw=(-304.778,308.131,8662.605,9003.798),zlim=(4700.,9000.))
        opt=dict(duct=50.,step=50.,snap=10.,round=True)
        report=G.calculate(area,opt)
        self.assertEqual(report['rows'][0]['status'],'review')
        issue,=G.location_issues(report)
        row=G.wall_candidate(area,opt,issue)
        self.assertTrue(row['confirmed_edge'])
        self.assertFalse(row['round'])
        self.assertEqual((row['width'],row['height'],row['bottom'],row['top']),(750.,390.,8610.,9000.))
        self.assertAlmostEqual(row['cut'],3.798)
        self.assertEqual(report['rows'][0]['status'],'review')
        area.update(existing=[self.old(10,w=750.,h=390.,z=8610.)],origins={10:[20,100,[13106535]]})
        again=G.calculate(area,opt)
        self.assertEqual(again['rows'][0]['status'],'exists')
        item,=G.location_issues(again)
        self.assertEqual((item['kind'],item['related']),('До края стены',[10]))
        self.assertNotIn('dimensions',item)
        with self.assertRaises(ValueError):
            G.wall_candidate(area,opt,issue)

    def test_confirm_edge_does_not_override_other_limits(self):
        area=self.area(service())
        area['passages'][0]['zlim']=(0,2071.)
        item,=G.location_issues(G.calculate(area))
        for edit in (dict(warnings=['partial']),dict(slabs=[slab(2071.)]),
                     dict(slabs=[slab(2074.)]),dict(existing=[self.old(10)],locked={10:'hidden'}),
                     dict(walls=[side_wall(-500,100)])):
            with self.assertRaises(ValueError):
                G.wall_candidate(dict(area,**edit),G.DEFAULTS,item)
        with self.assertRaises(ValueError):
            G.wall_candidate(area,dict(duct=200),item)
        with self.assertRaises(ValueError):
            G.wall_candidate(area,G.DEFAULTS,dict(item,link=900))
        area['passages'].extend(self.area(service(x=150,eid=2))['passages'])
        with self.assertRaises(ValueError):
            G.wall_candidate(area,G.DEFAULTS,item)

    def test_only_wall_has_an_action_and_bounds_are_not_extended(self):
        area=self.area(service())
        area['slabs']=[slab(2066)]
        self.assertNotIn('dimensions',G.location_issues(G.calculate(area))[0])
        area['slabs']=[]
        area['passages'][0]['zlim']=(1935.,3000.)
        issue,=G.location_issues(G.calculate(area))
        row=G.wall_candidate(area,G.DEFAULTS,issue)
        self.assertEqual(row['bottom'],1935.)
        self.assertEqual(row['cut'],10.)

    def test_wall_edge_limit_does_not_apply_to_slab_or_larger_mismatch(self):
        area=self.area(service())
        for bottom,top,expected in [(0,2074.5,'new'),(1925.5,3000,'new'),
                                    (0,2074.499,'review'),(1925.501,3000,'review')]:
            area['passages'][0]['zlim']=(bottom,top)
            row,=G.calculate(area)['rows']
            self.assertEqual(row['status'],expected)
            self.assertLessEqual(row['top'],top)
            self.assertGreaterEqual(row['bottom'],bottom)
        for wall_limits,z in [((0,2074.5),2074.5),((0,2074.5),2074.8),
                              ((0,3000),2074.7),((1925.5,3000),1925.2)]:
            area['passages'][0]['zlim']=wall_limits
            area['slabs']=[slab(z)]
            row,=G.calculate(area)['rows']
            self.assertEqual(row['status'],'review')
            self.assertEqual(row['wall_edge_delta'],0.)
            self.assertGreater(row['cut'],G.EPS)

    def test_slab_in_reserve_reduces_gap_without_clash(self):
        r = request(dict(service(),insulation=50), [slab(2076)])
        self.assertEqual((r['status'],r['cut'],r['top']-r['raw'][3]),('new',0,1))

    def test_insulation_cannot_merge_separate_openings(self):
        area = self.area(dict(service(),insulation=50),dict(service(x=360,eid=2),insulation=50))
        self.assertEqual(len(G.calculate(area)['rows']),2)
        self.assertEqual(len(G.calculate(area,dict(web=10))['rows']),1)

    def test_constrained_clearance_from_bare_service(self):
        r = request(service(), [slab(2110), slab(1900)])
        self.assertEqual((r['status'], r['width'], r['height'], r['depth']), ('new',350,210,120))
        self.assertEqual((r['bottom'],r['top']), (1900,2110))
        self.assertEqual(r['cut'], 0)

    def test_distance_to_slab_and_clearance_in_drawing(self):
        run = service()
        r = request(run, [slab(2110), slab(1900), slab(2400)])
        self.assertEqual((r['slab_above'], r['slab_below']), (2110, 1900))
        self.assertEqual(r['pads'], [75])
        self.assertEqual(r['slab_above']-r['raw'][3],35)
        self.assertEqual(r['raw'][2]-r['slab_below'],25)
        self.assertEqual(request(run,[slab(2900)])['slab_above'],2900)

    def test_snap_position_retains_requested_gaps(self):
        r = request(service(x=323.5, z=2877.8), snap=10)
        self.assertEqual((r['center'][0],r['bottom']), (320,2720))
        self.assertLessEqual(r['left'],r['padded'][0])
        self.assertGreaterEqual(r['right'],r['padded'][1])
        self.assertGreaterEqual(r['top'],r['padded'][3])

    def test_sloped_slab_uses_full_footprint(self):
        r = request(service(), [slab(2130, slope=.1)])
        self.assertAlmostEqual(r['top'], 2112.5)
        self.assertEqual(request(service(), [slab(2130, end=-250)])['top'],2150)

    def test_clash_requires_opt_in(self):
        a = request(service(), [slab(2066)])
        self.assertEqual((a['status'],a['cut'],a['top']),('review',9,2066))
        b = request(service(), [slab(2066)], allow_clipped=True)
        self.assertEqual((b['status'],b['cut'],b['top']),('new',9,2066))

    def test_foreign_slabs_clip_clearance_except_actual_service_clashes(self):
        body = dict(source=0, id=44, tris=slab(1900)+slab(2090))
        padding = dict(source=8, id=42, tris=slab(2120)+slab(2250))
        r = request(service(), [body, padding], all_slabs=False)
        self.assertEqual((r['status'],r['top']),('new',2120))
        self.assertEqual(r['ignored_slabs'],[(0,44,(1900,2090))])
        self.assertEqual(request(service(), [body, padding], all_slabs=True)['status'],'conflict')
        self.assertEqual(request(service(), [dict(body, source=20)])['status'],'conflict')

    def test_foreign_slab_at_edge_does_not_get_ignored(self):
        edge = dict(source=0, id=45, tris=slab(1900,end=-120)+slab(2090,end=-120))
        r = request(service(), [edge], all_slabs=False)
        self.assertFalse(r['ignored_slabs'])
        self.assertEqual(r['status'],'conflict')

    def test_oblique_and_rising(self):
        a = request(service(dx=100,dz=25),step=0)
        self.assertAlmostEqual(a['width'],410)
        self.assertAlmostEqual(a['height'],315)

    def test_round_fallback(self):
        run = service(w=100,h=100,is_round=True)
        self.assertTrue(request(run,round=True)['round'])
        self.assertFalse(request(run,[slab(2100)],round=True)['round'])

    def test_transition_on_face(self):
        run = service(w=250,h=250,is_round=True)
        run.update(start=(0,-60,2000),end=(0,65,2000))
        run['ends'][1] = dict(run['ends'][0],w=125,h=125)
        r = request(run,[slab(2116)])
        self.assertEqual((r['width'],r['cut'],r['status']), (400,9,'review'))

    def test_web_and_distinct_walls(self):
        rows = [request(service(x=0)), request(service(x=400,eid=2))]
        self.assertEqual(len(G.combine(rows,[],G.DEFAULTS)),2)
        r, = G.combine(rows,[],dict(G.DEFAULTS,web=50))
        self.assertEqual(r['ids'],[1,2])
        rows[1]['link_id']=2
        self.assertEqual(len(G.combine(rows,[],dict(G.DEFAULTS,web=50))),2)

    def test_rounding_does_not_bridge_video_gap(self):
        area=self.area(service(x=-199.57,z=2406.57,w=500,h=300),
                       service(x=350.28,z=2125,w=160,h=160,is_round=True,eid=2),
                       service(x=350.28,z=1870,w=125,h=125,is_round=True,eid=3))
        for r in area['passages']:
            r['zlim']=(0,2600)
        opt=dict(duct=50,step=50,snap=10,web=100,round=True)
        area['existing']=[self.old(10,x=-10,w=1000,h=850,z=1750)]
        area['origins']={10:[20,100,[1,2,3]]}
        a,b=G.calculate(area,opt)['rows']
        self.assertEqual((a['status'],a['existing_id'],a['split_count']),('update',10,2))
        self.assertEqual((b['status'],b['split_from'],b['ids']),('new',10,[2,3]))
        self.assertEqual((a['width'],a['height'],b['width'],b['height']),(650,400,300,550))
        self.assertEqual(b['left']-a['right'],75)
        self.assertEqual(len(G.calculate(area,dict(opt,web=120))['rows']),1)
        area['existing']=[self.old(10,x=-200,w=650,h=400,z=2200),
                          self.old(11,x=350,w=300,h=550,z=1750)]
        area['origins']={10:[20,100,[1]],11:[20,100,[2,3]]}
        self.assertEqual([r['status'] for r in G.calculate(area,opt)['rows']],['exists','exists'])

    def test_corner_overlap_requires_finer_step_to_split(self):
        area=self.area(service(x=675,z=2125,w=260,h=160),
                       service(x=377.5,z=1870,w=187.5,h=125,eid=2))
        area['passages'][0]['ids']=[1,3]
        area['passages'][1]['ids']=[2,4]
        area['existing']=[self.old(10,x=540,w=650,h=550,z=1750)]
        area['origins']={10:[20,100,[1,2,3,4]]}
        opt=dict(duct=50,step=50,snap=10,web=0)
        row,=G.calculate(area,opt)['rows']
        self.assertEqual(row['status'],'exists')
        self.assertIn('После округления',row['merge_note'])
        row,=G.calculate(area,dict(opt,web=100))['rows']
        self.assertIn('12,5 мм',row['merge_note'])
        opt.update(step=10,snap=0)
        a,b=G.calculate(area,opt)['rows']
        self.assertEqual((a['split_from'],b['existing_id']),(10,10))
        self.assertEqual((a['width'],a['height'],b['width'],b['height']),(290,230,360,260))
        self.assertAlmostEqual(b['bottom']-a['top'],7.5)
        self.assertEqual(len(G.calculate(area,dict(opt,web=100))['rows']),1)

    def test_split_requires_full_unambiguous_source_and_unlocked_parent(self):
        area=self.area(service(),service(x=500,eid=2))
        area['existing']=[self.old(10,x=250,w=850)]
        area['origins']={10:[20,100,[1,2]]}
        self.assertEqual([r['status'] for r in G.calculate(area)['rows']],['update','new'])
        for changes in (dict(locked={10:'partial'}),dict(warnings=['partial']),
                        dict(origins={}),dict(origins={10:[20,100,[1,2,3]]}),
                        dict(origins={10:[21,100,[1,2]]}),
                        dict(existing=area['existing']+[self.old(11,x=0)])):
            rows=G.calculate(dict(area,**changes))['rows']
            self.assertTrue(all('split_from' not in r and r['status']=='conflict' for r in rows))
        area['passages'][0]['ids']=[1,2]
        self.assertEqual([r['status'] for r in G.calculate(area)['rows']],['conflict','conflict'])

    def test_diagonal_gap_is_not_the_larger_of_two_offsets(self):
        area=self.area(service(),service(x=430,z=2380,eid=2))
        self.assertEqual(len(G.calculate(area,dict(web=100))['rows']),2)
        self.assertEqual(len(G.calculate(area,dict(web=114))['rows']),1)

    def test_empty_corner_of_group_does_not_attract_third_opening(self):
        area=self.area(service(),service(x=320,z=2280,eid=2),service(x=740,z=1920,eid=3))
        rows=G.calculate(area,dict(web=80))['rows']
        self.assertEqual([r['ids'] for r in rows],[[1,2],[3]])

    def test_group_reclips_and_rounds_once(self):
        rows = [request(service(x=0)),request(service(x=638,eid=3)),request(service(x=319,eid=2))]
        r, = G.combine(rows,[slab(2123)],G.DEFAULTS)
        self.assertEqual(r['width'],990)
        self.assertEqual(r['top'],2123)
        self.assertEqual(r['ids'],[1,2,3])
        self.assertEqual(len(r['sections']),3)

    def test_link_rotation(self):
        c, s = math.cos(.4), math.sin(.4)
        def rotate(p):
            x,y,z = p
            return c*x-s*y, c*y+s*x, z
        tris = [tuple(rotate(p) for p in tri) for tri in wall(-60)+wall(60)]
        hit, = G.through(G.wall_sides(tris),rotate((0,-200,1800)),rotate((0,200,1800)))
        self.assertAlmostEqual(hit[2],120)
        self.assertAlmostEqual(G.dot(hit[0],(c,s,0)),1)

    def test_conflict_never_blocks_other_rows(self):
        a = request(service(), [slab(2040)])
        b = request(service(x=150,eid=2))
        self.assertEqual([r['status'] for r in G.combine([a,b], [], G.DEFAULTS)],['review','new'])


def casing(x1,x2,y1,y2,z1=1900,z2=2100):
    a,b,c,d=[(x,y,z1) for x,y in ((x1,y1),(x2,y1),(x2,y2),(x1,y2))]
    e,f,g,h=[(x,y,z2) for x,y,z in (a,b,c,d)]
    return (quad(a,b,c,d)+quad(e,f,g,h)+quad(a,b,f,e)+quad(c,d,h,g)+
            quad(a,d,h,e)+quad(b,c,g,f))


def side_wall(l,r,front=-500,back=500,base=0,top=4500,eid=200,link=20):
    return dict(id=eid,source=link,zmin=base,zmax=top,tris=casing(l,r,front,back,base,top))


class SideWallTests(unittest.TestCase):
    def area(self,*walls):
        area=WallOpeningTests().area(service(w=100,h=100,is_round=True))
        area['walls']=walls
        return area

    def result(self,area,**kw):
        r,=G.calculate(area,dict({'round':True},**kw))['rows']
        return r

    def test_round_250_shift_left_and_right(self):
        for wall,offset in [(side_wall(-350,-85),40),(side_wall(85,350),-40)]:
            row=self.result(self.area(wall))
            self.assertTrue(row['round'])
            self.assertEqual(row['status'],'new')
            self.assertEqual((row['center'],row['width']),((offset,0,1875),250))
            self.assertEqual(row['raw'],(-50,50,1950,2050))
            self.assertEqual(row['side_gap'],35)
            self.assertLessEqual(abs(offset)+50,125)

    def test_vertical_wall_tolerance_does_not_allow_side_clash(self):
        for edge,status in [(85,'new'),(49.8,'conflict')]:
            area=self.area(side_wall(edge,350))
            area['passages'][0]['zlim']=(0.,2049.52)
            row=self.result(area)
            self.assertEqual(row['status'],status)
            self.assertEqual(row['top'],2049.52)
            if status=='new':
                self.assertAlmostEqual(row['wall_edge_delta'],.48)
                self.assertLessEqual(row['right'],edge)

    def test_wall_stops_at_depth_boundary_and_angled_tip(self):
        wall=side_wall(-400,-100)
        wall['tris']=[tuple((x+.5*y,y,z) for x,y,z in tri) for tri in wall['tris']]
        shifted=self.result(self.area(wall))
        self.assertAlmostEqual(shifted['left'],-70)
        self.assertEqual(shifted['width'],250)
        self.assertAlmostEqual(shifted['side_gap'],20)

    def test_tight_square_replaces_old_round_without_moving_network(self):
        area=self.area(side_wall(-300,-92),side_wall(89,300,eid=201))
        area['existing']=[WallOpeningTests.old(17,w=250,h=250,z=1875,diam=250)]
        r=self.result(area)
        self.assertEqual((r['existing_id'],r['status'],r['round'],r['width'],r['height']),
                         (17,'update',False,181,181))
        self.assertEqual((r['raw'],r['side_gap']),((-50,50,1950,2050),39))

    def test_previous_round_updated_once(self):
        area=self.area(side_wall(90,250,link=77,eid=100))
        old=WallOpeningTests.old
        area['existing']=[old(442,w=250,h=250,z=1875,diam=250)]
        row=self.result(area)
        self.assertEqual((row['status'],row['existing_id'],row['center'][0]),('update',442,-35))
        area['existing']=[old(442,x=-35,w=250,h=250,z=1875,diam=250)]
        self.assertEqual(self.result(area)['status'],'exists')

    def test_two_sides_square(self):
        r=self.result(self.area(side_wall(-220,-90),side_wall(80,290,eid=201)))
        self.assertFalse(r['round'])
        self.assertEqual((r['left'],r['right'],r['height'],r['width']),(-90,80,170,170))
        self.assertEqual(r['bottom'],1915)
        self.assertEqual(r['status'],'new')

    def test_no_service_clipping(self):
        r=self.result(self.area(side_wall(49,120)))
        self.assertEqual(r['status'],'conflict')
        self.assertIn('стен',r['note'])

    def test_height_depth_and_contact(self):
        for wall in [side_wall(-200,-70,base=2125),side_wall(-200,-70,top=1875),
                     side_wall(-200,-70,front=60),side_wall(-200,-70,back=-62),
                     side_wall(-300,-125)]:
            r=self.result(self.area(wall))
            self.assertEqual((r['center'][0],r['round'],r['status']),(0,True,'new'))
        r=self.result(self.area(side_wall(-200,-70,front=59)))
        self.assertEqual(r['center'][0],55)

    def test_shift_rechecks_slab(self):
        area=self.area(side_wall(85,350))
        area['slabs']=[slab(2040,end=-145)]
        r=self.result(area)
        self.assertFalse(r['round'])
        self.assertEqual(r['status'],'new')
        self.assertEqual(r['height'],r['width'])
        self.assertGreaterEqual(r['left'],-125)

    def test_host_end_and_real_link(self):
        r=self.result(self.area(side_wall(-500,95,front=-60,back=60,eid=100)))
        self.assertEqual(r['center'][0],-30)
        r=self.result(self.area(side_wall(-500,95,front=-60,back=60,eid=100,link=88)))
        self.assertEqual(r['status'],'conflict')

    def test_rotation_and_translation(self):
        c,s=math.cos(.7),math.sin(.7)
        def rotate(p):
            x,y,z=p
            return 5000+c*x-s*y,-2700+s*x+c*y,z
        wall=side_wall(-300,-100)
        wall['tris']=[tuple(rotate(p) for p in tri) for tri in wall['tris']]
        area=self.area(wall)
        dx=G.dot((c,s),(5000,-2700))
        plane=G.dot((-s,c),(5000,-2700))
        area['passages'][0].update(axis3=(c,s,0),normal=(-s,c,0),plane=plane,
                                   raw=(dx-50,dx+50,1950,2050))
        r=self.result(area)
        for actual,expected in zip(r['center'],rotate((25,0,1875))):
            self.assertAlmostEqual(actual,expected)

    def test_combining_cannot_bridge_another_wall(self):
        area=WallOpeningTests().area(service(x=-135,w=100,h=100,is_round=True),
                                     service(x=135,w=100,h=100,is_round=True,eid=2))
        area['walls']=[side_wall(-30,30)]
        rows=G.calculate(area,dict(round=True,web=100))['rows']
        self.assertEqual(len(rows),2)
        self.assertEqual([(r['left'],r['right']) for r in rows],[(-280,-30),(30,280)])


def part(*meshes, eid=9, connections=(), ports=()):
    return dict(id=eid,meshes=meshes,connections=connections,ports=list(ports),
                bounds=[(min(d),max(d)) for d in zip(*(p for m in meshes for tri in m for p in tri))],
                key='duct',systems=['B'],label='damper')


class FittingTests(unittest.TestCase):
    def setUp(self):
        self.faces=G.wall_sides(wall(-60)+wall(60))

    def hits(self,parts,runs=None):
        return list(G.fitting_passages(self.faces,parts,runs or []))

    def test_damper_external_motor_excluded_and_body_clearance(self):
        valve=part(casing(-100,100,-120,120),casing(100,400,60,90,1950,2200))
        row,=self.hits([valve])
        self.assertEqual(row['raw'],(-100,100,1900,2100))
        self.assertEqual(row['kind'],'duct')
        self.assertEqual(G.dimension(row,75,[],G.DEFAULTS)['width'],350)

    def test_elbow_and_three_ports(self):
        for extra in ([],[(0,-120,2000)]):
            branch=part(casing(-80,80,-80,80),casing(50,210,-20,20),
                        ports=[(210,0,2000),(0,80,2000)]+extra)
            row,=self.hits([branch])
            self.assertEqual(row['raw'],(-80,210,1900,2100))
            self.assertFalse(row['circular'])

    def test_wall_ends_and_one_sided_contact(self):
        for mesh in [casing(3100,3400,-80,80), casing(0,100,-80,30),
                     casing(0,100,60,200),casing(0,100,-90,90,4800,5200)]:
            self.assertFalse(self.hits([part(mesh)]))

    def test_join_inside_wall_requires_actual_connected_visible_stubs(self):
        upstream=dict(service(eid=1),key='duct',end=(0,-20,2000))
        downstream=dict(service(eid=2),key='duct',start=(0,20,2000))
        body=casing(-130,130,-20,20)
        fitting=part(body,connections=[(1,upstream['end']),(2,downstream['start'])])
        row,=self.hits([fitting],[upstream,downstream])
        self.assertEqual(row['ids'],[1,2,9])
        self.assertEqual(row['raw'],(-130,130,1900,2100))
        self.assertFalse(self.hits([fitting],[upstream]))
        self.assertFalse(self.hits([part(body)],[upstream,downstream]))
        self.assertFalse(self.hits([fitting],[dict(upstream,key='pipe'),downstream]))

    def test_round_stub_and_circular_neck_fit_with_clearance(self):
        for diameter,x,z,d in [(125,346.25,1870,250),(160,675,2125,300)]:
            # Симметричное сечение на гранях цилиндрического патрубка.
            r=diameter*.5
            points=[(x+r*math.cos(i*math.pi/8),z+r*math.sin(i*math.pi/8)) for i in range(16)]
            mesh=[]
            for (u,v),(w,t) in zip(points,points[1:]+points[:1]):
                mesh+=quad((u,-90,v),(w,-90,t),(w,-40,t),(u,-40,v))
            upstream=dict(service(x=x,z=z,w=diameter,h=diameter,is_round=True),
                          key='duct',start=(x,-40,z))
            fitting=dict(part(mesh,connections=[(1,upstream['start'])]),circular=True)
            row,=self.hits([fitting],[upstream])
            opt=dict(G.DEFAULTS,round=True,snap=10,step=50)
            result=G.dimension(dict(row),50,[],opt)
            self.assertTrue(result['round'])
            self.assertEqual(result['width'],d)
            self.assertFalse(G.dimension(dict(row),50,[],dict(opt,round=False))['round'])
            self.assertFalse(G.dimension(dict(row),50,[slab(z+100)],opt)['round'])
            rect,=self.hits([dict(fitting,circular=False)],[upstream])
            self.assertFalse(G.dimension(rect,50,[],opt)['round'])

    def test_square_box_does_not_prove_round_fitting_clearance(self):
        fitting=dict(part(casing(-80,80,-80,80,1920,2080)),circular=True)
        row,=self.hits([fitting])
        result=G.dimension(row,50,[],dict(G.DEFAULTS,round=True,step=50))
        self.assertEqual((result['width'],result['height']),(300,300))
        self.assertFalse(result['round'])

    def test_disconnected_meshes_cannot_bridge_empty_space(self):
        self.assertFalse(self.hits([part(casing(0,100,-130,-10),casing(0,100,10,110))]))

    def test_plan_auto_position_avoids_next_opening(self):
        row=dict(center=(0,-13,4500),axis3=(0,1,0),normal=(-1,0,0),width=10,depth=1)
        obstacle=G.opening_box(row,(0,-1),(1,0),1)
        self.assertEqual(obstacle,(8,-.5,18,.5))
        _,near,_=G.tag_position((0,0),(-5,-2,5,2),'auto',(1,0),1,1,1,[obstacle])
        self.assertLess(near[0],0)

    def test_connected_fittings_one_passage(self):
        a=part(casing(-50,50,-100,0),connections=[(10,(0,0,2000))])
        b=part(casing(-100,100,0,100),eid=10)
        row,=self.hits([a,b])
        self.assertEqual(row['ids'],[9,10])
        a['connections']=[(10,(0,80,2000))]
        self.assertFalse(self.hits([a,b]))

    def test_rotated_wall(self):
        def rotate(tris):
            return [tuple((4000-y,x+1200,z) for x,y,z in tri) for tri in tris]
        self.faces=G.wall_sides(rotate(wall(-60)+wall(60)))
        row,=self.hits([part(rotate(casing(-80,80,-90,90)))])
        self.assertEqual(row['raw'],(1120,1280,1900,2100))
        self.assertEqual(row['depth'],120)


class VisibilityAndTags(unittest.TestCase):
    def setUp(self):
        import ast
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        path = Path(__file__).resolve().parents[1] / 'lib/xyz_wall_openings.py'
        code = ast.parse(path.read_text(encoding='utf8'))
        names = ('_hidden_filters','Visible','_contexts','tag_openings','_place_tag','_tag_bounds','_align_leader','move_tag','opening_tag',
                 '_update_one','_tags_for','_tag_state','_tag_moved','_restore_tag','_redirect_tag','update_openings')
        code.body = [fn for fn in code.body if getattr(fn,'name',None) in names]
        self.db = Mock()
        self.ns = NS
        self.scope = dict(DB=self.db,idv=int,G=G,math=math,MM=304.8,unicode=str,RegenerationFailedException=ArithmeticError)
        exec(compile(code, str(path), 'exec'), self.scope)
        self.doc = NS(IsWorkshared=True)
        self.view = NS(Id=1,GetFilters=lambda:[],GetCategoryHidden=lambda c: c==91,
                       IsTemporaryHideIsolateActive=lambda:True, IsWorksetVisible=lambda w:w!=3,
                       IsElementVisibleInTemporaryViewMode=lambda mode,i:i!=9,
                       GetLinkOverrides=lambda i:None)
        self.host = self.scope['Visible'](self.doc,self.view)

    def element(self,i=1,ws=1,cat=7,hidden=False):
        return self.ns(Id=i,WorksetId=ws,Category=self.ns(Id=cat),IsHidden=lambda v:hidden)

    def test_hidden_workset_category_element_and_temporary_isolation(self):
        for el in [self.element(ws=3),self.element(cat=91),self.element(hidden=True),self.element(i=9)]:
            self.assertFalse(self.host.accepts(el))
        self.assertTrue(self.host.accepts(self.element()))
        self.view.IsWorksetVisible=lambda w:True
        self.assertTrue(self.scope['Visible'](self.doc,self.view).accepts(self.element(ws=3)))

    def test_hidden_link_and_instance_collector(self):
        visible,off,unloaded = self.element(6),self.element(7,ws=3),self.element(8)
        visible.Name='model.ifc'
        visible.GetLinkDocument=lambda:self.ns(IsWorkshared=False)
        visible.GetTotalTransform=lambda:None
        visible.GetTypeId=lambda:20
        unloaded.GetLinkDocument=lambda:None
        fec = self.db.FilteredElementCollector
        fec.return_value.OfClass.return_value=[visible,off,unloaded]
        host,linked = self.scope['_contexts'](self.host)
        # Workset IDs from different documents must not be compared.
        wall=self.element(ws=3)
        fec.return_value.OfCategory.return_value.WhereElementIsNotElementType.return_value.WherePasses.return_value=[wall]
        self.assertEqual(list(linked.elements('Wall',0)),[wall])
        fec.assert_called_with(self.doc,self.view.Id,visible.Id)
        fec.side_effect=TypeError('no link collector')
        with self.assertRaises(ValueError):
            list(linked.elements('Floor',0))
        fec.assert_called_with(self.doc,self.view.Id,visible.Id)

    def test_view_filters(self):
        from unittest.mock import patch
        self.doc.GetElement=lambda i:i
        self.view.GetFilters=lambda:[21,22,23]
        self.view.GetFilterVisibility=lambda i:i==22
        self.view.GetIsFilterEnabled=lambda i:i!=23
        host=self.scope['Visible'](self.doc,self.view)
        self.assertEqual(host.filters,[21])
        with patch.dict(sys.modules,xyz_filters=self.ns(applies=lambda d,f,e,*a:(e.Id==4,''))):
            self.assertFalse(host.accepts(self.element(4)))
            self.assertTrue(host.accepts(self.element(5)))

    def test_tag_axes_and_offset_from_actual_label(self):
        for mode,axis,horizontal in [('auto',(1,0),True),('auto',(0,1),False),
                                     ('vertical',(1,0),False),('horizontal',(0,1),True)]:
            (x,y),edge,rect=G.tag_position((90,15),(-4,-2,8,1),mode,axis,10,2,1,[])
            if horizontal:
                self.assertEqual((edge[1],y-.5),(15,15))
                self.assertEqual(edge[0],x-4)
            else:
                self.assertEqual((edge[0],x+2),(90,90))
                self.assertEqual(edge[1],y-2)
            self.assertNotEqual(rect,G.tag_position((90,15),(-4,-2,8,1),mode,axis,10,2,1,[rect])[2])

    def test_tag_family_and_leader_in_rotated_plan(self):
        from unittest.mock import Mock
        class V:
            def __init__(self,x,y,z):
                self.X,self.Y,self.Z=x,y,z
            def Add(self,p):
                return V(self.X+p.X,self.Y+p.Y,self.Z+p.Z)
            def Subtract(self,p):
                return self.Add(p.Multiply(-1))
            def Multiply(self,t):
                return V(self.X*t,self.Y*t,self.Z*t)
            def DotProduct(self,p):
                return self.X*p.X+self.Y*p.Y+self.Z*p.Z
        self.db.XYZ=V
        self.view.RightDirection,self.view.UpDirection=V(0,1,0),V(-1,0,0)
        self.view.Scale=100.
        anchor=V(10,20,30)
        symbol=self.ns(Id=4321,IsActive=True)
        el=self.ns(Location=self.ns(Point=anchor))
        options={'tag_symbol':symbol}
        tag=Mock(Id=55,TagText='ОТ 1350x326 +8.674',TagHeadPosition=anchor)
        tag.GetTaggedReferences.return_value=['ref']
        tag.GetLeaderEnd.return_value=anchor
        tag.HasLeaderElbow.return_value=True
        tag.get_BoundingBox.return_value=self.ns(Min=V(9,18,30),Max=V(11,22,30),
                                                Transform=self.ns(OfPoint=lambda p:p))
        tag.GetLeaderElbow.side_effect=lambda ref:tag.SetLeaderElbow.call_args.args[1]
        self.db.IndependentTag.Create.return_value=tag
        for direction in ('horizontal','vertical'):
            options['direction']=direction
            tag.TagHeadPosition=anchor
            self.scope['_place_tag'](Mock(),self.view,el,dict(axis3=(0,1,0),width=1350,depth=120),options,[])
            self.assertEqual(self.db.IndependentTag.Create.call_args.args[1],4321)
            tag.SetLeaderEnd.assert_called_with('ref',anchor)
            for pt in (tag.TagHeadPosition,tag.GetLeaderElbow('ref')):
                if direction=='horizontal':
                    self.assertEqual(pt.X,anchor.X)
                    self.assertGreater(pt.Y,anchor.Y)
                else:
                    self.assertEqual(pt.Y,anchor.Y)
                    self.assertLess(pt.X,anchor.X)

        tx=self.db.Transaction.return_value
        tx.Start.return_value=tx.GetStatus.return_value=self.db.TransactionStatus.Started
        tx.Commit.return_value=self.db.TransactionStatus.Committed
        options['tag_boxes']={55:(0,0,1,1)}
        self.scope['move_tag'](Mock(),self.view,tag,V(12,5,0),options)
        self.assertEqual(options['tag_boxes'],{55:(3,-11,7,-9)})
        tag.SetLeaderEnd.assert_called_with('ref',anchor)
        self.assertEqual(tag.TagHeadPosition.X,10)
        self.assertEqual(tag.TagHeadPosition.Y,5)
        tag.get_BoundingBox.return_value=None
        with self.assertRaises(ValueError):
            self.scope['move_tag'](Mock(),self.view,tag,V(1,19,0),options)
        tx.RollBack.assert_called_once()
        self.assertEqual(options['tag_boxes'],{55:(3,-11,7,-9)})

    def test_manual_position_both_axes_and_offset_label(self):
        for target,center in [((100,5),(100,0)),((-10,1),(-10,0)),((2,10),(0,10)),((0,-1),(0,-5))]:
            head,near,rect=G.moved_tag_position((0,0),(-3,-1,5,3),target,3)
            self.assertEqual((head[0]+1,head[1]+1),center)
            self.assertEqual((rect[0]+4,rect[1]+2),center)
            self.assertEqual(near[0]*near[1],0)

    def test_move_rejects_other_tags_and_pinned(self):
        class Tag:
            OwnerViewId=1
            Pinned=IsOrphaned=False
            def GetTypeId(self):return 11
            def GetTaggedReferences(self):return [12]
        tag=Tag()
        self.db.IndependentTag=Tag
        symbol=self.ns(FamilyName='db_М_Отверстия')
        self.doc.GetElement=lambda i:tag if i==10 else symbol
        check=lambda:self.scope['opening_tag'](self.doc,self.view,self.ns(ElementId=10))
        self.assertIs(check(),tag)
        tag.Pinned=True
        with self.assertRaises(ValueError):check()
        tag.Pinned=False
        symbol.FamilyName='Other'
        with self.assertRaises(ValueError):check()

    def test_merge_keeps_references_and_both_tag_heads(self):
        from unittest.mock import Mock
        class NetList(list):
            def Add(self,x):self.append(x)
        self.db.ElementId=int
        self.db.Reference=lambda el:self.ns(ElementId=el.Id)
        self.scope['List']={self.db.Reference:NetList}
        survivor=self.ns(Id=21,LevelId=10)
        self.scope['place']=Mock(return_value=[survivor])
        doc=Mock()
        doc.GetElement.return_value=self.ns(Id=22,Pinned=False,GroupId=-1,LevelId=10)
        doc.Delete.return_value=[22]
        tags={}
        for i in (21,22):
            tag=Mock(OwnerViewId=1,GroupId=-1,IsOrphaned=False,Pinned=False,HasLeader=False)
            refs=[self.ns(ElementId=i)]
            tag.GetTaggedReferences.return_value=refs
            tag.AddReferences.side_effect=refs.extend
            tag.RemoveReferences.side_effect=lambda items,refs=refs:refs.remove(items[0])
            tag.TagHeadPosition.DistanceTo.return_value=0.
            tags[i]=[tag]
        row=dict(existing_id=21,absorb=[22])
        result=self.scope['_update_one'](doc,self.view,row,dict(symbol=1),tags)
        self.assertEqual(result,(survivor,True))
        self.assertEqual(tags[22][0].GetTaggedReferences()[0].ElementId,21)
        doc.Delete.assert_called_once_with(22)
        doc.Delete.return_value=[22,1000]
        with self.assertRaisesRegex(ValueError,'зависимые'):
            self.scope['_update_one'](doc,self.view,row,dict(symbol=1),{21:[],22:[]})

    def test_regeneration_retries_head_and_free_leader_after_reference_change(self):
        from unittest.mock import Mock
        self.db.ElementId=int
        ref=self.ns(ElementId=21)
        head,end,drift=Mock(),Mock(),Mock()
        head.DistanceTo.return_value=end.DistanceTo.return_value=0.
        drift.DistanceTo.return_value=149.7819/304.8
        tag=Mock(OwnerViewId=1,GroupId=-1,IsOrphaned=False,Pinned=False,HasLeader=True,
                 LeaderEndCondition=self.db.LeaderEndCondition.Free,TagHeadPosition=head)
        tag.GetTaggedReferences.return_value=[ref]
        tag.GetLeaderEnd.return_value=end
        tag.HasLeaderElbow.return_value=False
        positions=[]
        def set_end(r,pt):
            positions.append(pt)
            tag.GetLeaderEnd.return_value=pt
        tag.SetLeaderEnd.side_effect=set_end
        doc=Mock()
        def regen():
            if len(positions)==1:
                tag.TagHeadPosition=drift
                tag.GetLeaderEnd.return_value=drift
        doc.Regenerate.side_effect=regen
        el=self.ns(Id=21,LevelId=10)
        doc.GetElement.return_value=el
        self.scope.update(place=Mock(return_value=[el]),_xyz=lambda p:end,_pt=lambda p:(0,0,0))
        row=dict(existing_id=21,absorb=[],center=(0,0,0),axis3=(1,0,0),normal=(0,1,0),width=900,depth=120)
        self.scope['_update_one'](doc,self.view,row,dict(symbol=1),{21:[tag]})
        self.assertEqual(positions,[end,end])
        self.assertIs(tag.TagHeadPosition,head)
        self.assertIs(tag.GetLeaderEnd(ref),end)

    def test_tag_position_is_checked_in_owner_view_and_must_keep_reference(self):
        from unittest.mock import Mock
        doc=Mock()
        doc.GetElement.return_value=self.ns(RightDirection='x',UpDirection='y')
        owner=self.ns(Id=21)
        head=Mock()
        head.DistanceTo.return_value=149.7819/304.8
        tag=Mock(IsOrphaned=False,OwnerViewId=88,TagHeadPosition=head)
        tag.GetTaggedReferences.return_value=[self.ns(ElementId=21)]
        target=tag,Mock(),None,None
        moved=self.scope['_tag_moved']
        self.assertTrue(moved(doc,owner,target))
        delta=head.Subtract.return_value
        delta.DotProduct.side_effect=lambda axis:0. if axis in ('x','y') else 149.7819/304.8
        self.assertFalse(moved(doc,owner,target,True))
        doc.GetElement.assert_called_with(88)
        doc.GetElement.return_value.UpDirection='z'
        self.assertTrue(moved(doc,owner,target,True))
        tag.GetTaggedReferences.return_value=[self.ns(ElementId=22)]
        with self.assertRaisesRegex(ValueError,'привязку'):
            moved(doc,owner,target,True)

    def test_update_failure_rolls_back_only_one_group(self):
        from unittest.mock import Mock
        tx=self.db.SubTransaction.return_value
        tx.Start.return_value=tx.GetStatus.return_value=self.db.TransactionStatus.Started
        tx.Commit.return_value=self.db.TransactionStatus.Committed
        self.scope['_tags_for']=Mock(return_value={})
        self.scope['_update_one']=Mock(side_effect=[ValueError('protected'),('kept',True),('other',False)])
        rows=[dict(status='update',existing_id=i,absorb=[]) for i in (1,2,3)]
        pending=self.scope['update_openings'](self.doc,self.view,rows,{})
        self.assertEqual(pending,[('other',rows[2])])
        self.assertEqual(rows[0]['status'],'conflict')
        self.assertEqual(tx.Commit.call_count,2)
        tx.RollBack.assert_called_once()

    def test_tag_failure_is_local(self):
        from unittest.mock import Mock
        tx=self.db.SubTransaction.return_value
        tx.Start.return_value=tx.GetStatus.return_value=self.db.TransactionStatus.Started
        tx.Commit.return_value=self.db.TransactionStatus.Committed
        self.view.RightDirection=self.view.UpDirection=self.ns(X=1,Y=0)
        self.scope['_place_tag']=Mock(side_effect=[ValueError('bad tag'),(14,(1,2,3,4))])
        options={}
        errors=self.scope['tag_openings'](self.doc,self.view,[1,2],[{},{}],options)
        self.assertEqual(errors,['bad tag'])
        self.assertEqual(options['tag_boxes'],{14:(1,2,3,4)})
        tx.RollBack.assert_called_once()
        tx.Commit.assert_called_once()


class LevelTests(unittest.TestCase):
    def setUp(self):
        import ast
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        path = Path(__file__).resolve().parents[1] / 'lib/xyz_wall_openings.py'
        code = ast.parse(path.read_text(encoding='utf8'))
        names = ('_verify_level','_change_level','_level_id','_setting_changes','_tag_state','place',
                 '_update_one','update_openings','scan')
        code.body = [fn for fn in code.body if getattr(fn,'name',None) in names]
        class V:
            def __init__(self,x,y,z):self.X,self.Y,self.Z=x,y,z
            def Subtract(self,p):return V(self.X-p.X,self.Y-p.Y,self.Z-p.Z)
            def GetLength(self):return math.sqrt(self.X**2+self.Y**2+self.Z**2)
            def DistanceTo(self,p):return self.Subtract(p).GetLength()
        self.V=V
        self.l1=NS(Id=1,ProjectElevation=0.)
        self.l2=NS(Id=2,ProjectElevation=5000./304.8)
        self.level=self.l2
        self.origin=V(100,30,8700./304.8)
        self.loc=NS(Point=self.origin,Rotation=0.)
        self.db=Mock()
        self.doc=Mock()
        self.scope=dict(DB=self.db,BIP=NS(FAMILY_LEVEL_PARAM='level',INSTANCE_ELEVATION_PARAM='z',
                                         INSTANCE_FREE_HOST_OFFSET_PARAM='z2'),
                        G=G,MM=304.8,idv=int,W='w',H='h',D='d',T='t',ROUND='round',
                        _positive=lambda el,k:100.,unicode=str,RegenerationFailedException=ArithmeticError,
                        _tags_for=lambda *args:{5:[]})
        exec(compile(code,str(path),'exec'),self.scope)
        def set_level(i):
            old=self.level
            self.level=self.l1 if i==1 else self.l2
            # Revit keeps relative offset, resulting in a jump.
            self.loc.Point=V(100,30,self.loc.Point.Z+self.level.ProjectElevation-old.ProjectElevation)
            return True
        def set_offset(offset):
            self.loc.Point=V(100,30,offset+self.level.ProjectElevation)
            return True
        self.lp=NS(IsReadOnly=False,Set=set_level,AsElementId=lambda:self.level.Id)
        self.op=NS(IsReadOnly=False,HasValue=True,StorageType=self.db.StorageType.Double,
                   AsDouble=lambda:self.loc.Point.Z-self.level.ProjectElevation,Set=set_offset)
        self.el=NS(Id=5,LevelId=2,GroupId=-1,Pinned=False,Location=self.loc,Symbol=NS(FamilyName='rect'),
                   GetTypeId=lambda:self.el.Symbol.Id,
                   get_Parameter=lambda k:{'level':self.lp,'z':self.op}.get(k))
        for tx in [self.db.Transaction.return_value,self.db.SubTransaction.return_value]:
            tx.Start.return_value=tx.GetStatus.return_value=self.db.TransactionStatus.Started
            tx.Commit.return_value=self.db.TransactionStatus.Committed

        self.db.ElementId=int
        self.doc.GetElement.return_value=self.el
        self.view=NS(GenLevel=self.l2,Id=80)
        self.row=dict(status='update',existing_id=5,absorb=[],keep_geometry=True)
        self.el.Symbol.Id=821

    def test_new_and_existing_share_selected_level(self):
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        symbol=NS(FamilyName='rect',IsActive=True,Id=821)
        self.el.Symbol=symbol
        self.el.HandOrientation=(1,0,0)
        self.el.LookupParameter=lambda k:None
        self.scope.update(math=math,_pt=lambda pt:pt,_xyz=lambda pt:self.origin,_set=Mock(),
                          _remember=Mock(),StructuralType=NS(NonStructural=1))
        self.doc.IsWorkshared=False
        self.doc.Create.NewFamilyInstance.return_value=self.el
        self.doc.GetElement.return_value=self.el
        self.db.ElementId=int
        view=NS(GenLevel=self.l1)
        row=dict(status='new',round=False,width=100,height=100,depth=100,cut=0,center=(0,0,0),
                 axis3=(1,0,0),systems=[],ids=[1],wall_id=1,link_id=0)
        self.scope['place'](self.doc,view,[row],symbol,dict(level=self.l2))
        self.doc.Create.NewFamilyInstance.assert_called_once_with(self.origin,symbol,self.l2,1)
        row.update(status='update',existing_id=5,absorb=[])
        symbol2=NS(FamilyName='rect',IsActive=True,Id=822)
        self.scope['update_openings'](self.doc,view,[row],dict(level=self.l1,symbol=symbol2))
        self.assertEqual(row['status'],'update',row)
        self.assertIs(self.el.Symbol,symbol2)
        self.assertIs(self.level,self.l1)
        self.assertAlmostEqual(self.op.AsDouble()*304.8,8700.)
        self.assertEqual(self.doc.Create.NewFamilyInstance.call_count,1)
        self.assertEqual(self.scope['_remember'].call_count,2)

    def test_round_trip_across_five_metres(self):
        for family in ('rect','round'):
            self.el.Symbol.FamilyName=family
            for level,offset in [(self.l1,8700.),(self.l2,3700.)]:
                result=self.scope['_change_level'](self.doc,self.el,level,[])
                self.assertAlmostEqual(result,offset)
                self.assertAlmostEqual(self.op.AsDouble()*304.8,offset)
                self.assertAlmostEqual(self.loc.Point.DistanceTo(self.origin),0.)
        self.db.ElementTransformUtils.MoveElement.assert_not_called()

    def test_negative_offset_and_nonzero_project_elevation(self):
        self.l1.ProjectElevation=10000./304.8
        self.assertAlmostEqual(self.scope['_change_level'](self.doc,self.el,self.l1,[]),-1300.)

    def test_level_only_box_then_same_box_without_writes(self):
        from unittest.mock import Mock
        case=WallOpeningTests()
        area=case.area(service())
        area['existing']=[case.old(5)]
        self.scope['collect_area']=Mock(return_value=area)
        self.scope['place']=Mock()
        opt=dict(level=self.l1,symbol=self.el.Symbol)
        scan=lambda:self.scope['scan'](self.doc,self.view,None,None,opt)['rows'][0]
        row=scan()
        self.assertTrue(row['keep_geometry'])
        self.assertEqual(row['status'],'update')
        self.scope['update_openings'](self.doc,self.view,[row],opt)
        self.assertIs(self.level,self.l1)
        self.assertAlmostEqual(self.loc.Point.DistanceTo(self.origin),0.)
        self.assertAlmostEqual(self.op.AsDouble()*304.8,8700.)
        self.assertEqual(scan()['status'],'exists')
        self.scope['place'].assert_not_called()
        self.db.SubTransaction.return_value.Commit.assert_called_once()

    def test_locked_or_ambiguous_never_rebound(self):
        case=WallOpeningTests()
        area=case.area(service())
        area.update(existing=[case.old(5)],changes={5:{'level'}})
        for key,value in [('locked',{5:'hidden'}),('locked',{5:'partial'}),
                          ('origins',{5:[20,100,[1,3]]}),('warnings',['bad scan'])]:
            row,=G.calculate(dict(area,**{key:value}))['rows']
            self.assertEqual(row['status'],'conflict')

    def test_only_type_or_missing_tag_can_trigger_update(self):
        from unittest.mock import Mock
        case=WallOpeningTests()
        area=case.area(service())
        area['existing']=[case.old(5)]
        self.scope['collect_area']=Mock(return_value=area)
        scan=lambda opt:self.scope['scan'](self.doc,self.view,None,None,opt)['rows'][0]
        changed=scan(dict(symbol=Mock(Id=822)))
        self.assertEqual(changed['status'],'update')
        self.assertFalse(changed['keep_geometry'])
        tags=self.db.FilteredElementCollector.return_value.OfClass
        tags.return_value=[]
        opt=dict(tag_symbol=Mock(Id=99))
        missing=scan(opt)
        self.assertEqual(missing['status'],'update')
        self.assertTrue(missing['keep_geometry'])
        tag=Mock()
        tag.GetTaggedLocalElementIds.return_value=[5]
        tags.return_value=[tag]
        self.assertEqual(scan(opt)['status'],'exists')

    def test_locked_and_failed_offset_rollback(self):
        self.lp.IsReadOnly=True
        def update():
            row=dict(self.row)
            self.scope['update_openings'](self.doc,self.view,[row],dict(level=self.l1))
            self.assertEqual(row['status'],'conflict')
            return row['note']
        self.assertIn('недоступен',update())
        self.lp.IsReadOnly=False
        self.op.Set=lambda value:True
        self.assertIn('координаты',update())
        self.assertEqual(self.db.SubTransaction.return_value.RollBack.call_count,2)
        self.db.SubTransaction.return_value.Commit.assert_not_called()

    def test_wrong_reported_elevation_rejected(self):
        self.op.AsDouble=lambda:0.
        with self.assertRaisesRegex(ValueError,'отметка'):
            self.scope['_change_level'](self.doc,self.el,self.l1,[])


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        import ast
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        path = Path(__file__).resolve().parents[1] / 'XYZ.tab/Model.panel/WallOpenings.pushbutton/script.py'
        code = ast.parse(path.read_text(encoding='utf8'))
        names = ('_mapping','_number','_preferences','_choice','SETTINGS_KEY','NUMS','CHECKS','SWITCHES')
        window = next(n for n in code.body if isinstance(n,ast.ClassDef) and n.name=='Window')
        code.body = [n for n in code.body if getattr(n,'name',None) in names or
                     (isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None) in names)]
        code.body.append(next(n for n in window.body if getattr(n,'name',None)=='save_preferences'))
        self.store=Mock()
        self.store.get.return_value={}
        self.ns=dict(xyz_settings=self.store,G=G)
        exec(compile(code,str(path),'exec'),self.ns)
        self.w=NS(project='A',floor='floor1',direction=NS(SelectedIndex=2))
        for field in self.ns['NUMS']:
            setattr(self.w,field,NS(Text='62,75'))
        for ctrl,_ in self.ns['CHECKS']+self.ns['SWITCHES']:
            setattr(self.w,ctrl,NS(IsChecked=True,IsEnabled=True))
        for key,cb in [('levels','levelChoice'),('rects','rectType'),('rounds','roundType'),('tags','tagType')]:
            setattr(self.w,key,[NS(UniqueId=key+'1'),NS(UniqueId=key+'2')])
            setattr(self.w,cb,NS(SelectedIndex=1))

    def test_inactive_fields_keep_values_and_ids_survive_reordering(self):
        self.w.ckPipe.IsChecked=False
        self.w.merge.IsChecked=False
        self.w.tray.Text='0'
        self.ns['save_preferences'](self.w)
        key,data=self.store.set.call_args.args
        self.assertEqual(key,'wall_openings')
        self.assertFalse(data['flags']['ckPipe'])
        self.assertEqual(data['fields']['tray'],'0')
        self.assertEqual(self.ns['_number'](data['fields']['pipe']),62.75)
        self.assertEqual(data['fields']['web'],'62,75')
        self.assertEqual(data['direction'],2)
        local=data['projects']['A']
        self.assertEqual(local['levels']['floor1'],'levels2')
        self.assertEqual(self.ns['_choice'](self.w.tags[::-1],local['tag'],1),0)
        self.assertEqual(self.ns['_choice'](self.w.tags,'deleted',1),1)
        self.store.get.return_value=data
        self.ns['save_preferences'](self.w)
        self.store.set.assert_called_once()

    def test_invalid_input_and_absent_family_preserve_last_valid_choice(self):
        self.store.get.return_value={'fields':{'duct':'47'},'flags':{'tag':True},
                                    'projects':{'A':{'levels':{'floor2':'other'}},'B':{'rect':'b'}}}
        self.w.duct.Text='-1'
        self.w.tag.IsEnabled=self.w.tag.IsChecked=False
        self.w.tags=[]
        self.ns['save_preferences'](self.w)
        data=self.store.set.call_args.args[1]
        self.assertEqual(data['fields']['duct'],'47')
        self.assertTrue(data['flags']['tag'])
        self.assertEqual(data['projects']['A']['levels']['floor2'],'other')
        self.assertEqual(data['projects']['B']['rect'],'b')


class IssueTests(unittest.TestCase):
    def test_repeated_frame_refreshes_only_local_issues(self):
        old=dict(center=(100,100,0))
        remote=dict(center=(500,500,0))
        history=[old,remote]
        report=dict(rows=[dict(status='conflict',note='ambiguous',related=[55],
                               ids=[1,2],center=(50,50,10),wall_id=123,systems=['P'])],
                    issues=[dict(kind='warning',ids=[99],note='missing',center=(10,20,0))])
        for i in range(2):
            G.record_area(history,report,(200,200,0),(0,0,0))
            self.assertEqual(len(history),3)
            self.assertEqual(history[1]['related'],[55])
            self.assertEqual(history[1]['wall'],123)
            self.assertEqual(history[2]['ids'],[99])
        G.record_area(history,dict(rows=[]),(0,0,0),(200,200,0))
        self.assertEqual(history,[remote])

    def test_both_passages_reference_same_existing_opening(self):
        case=WallOpeningTests()
        area=case.area(service(),service(x=450,eid=2))
        area['existing']=[case.old(3,x=220,w=700)]
        rows=G.location_issues(G.calculate(area))
        self.assertEqual([r['related'] for r in rows],[[3],[3]])
        self.assertNotEqual(rows[0]['center'],rows[1]['center'])

    def test_tag_failure_locates_even_a_created_row(self):
        report=dict(rows=[dict(status='exists'),dict(status='new',tag_error='failed',
                          ids=[23],center=(20,30,0))])
        item,=G.location_issues(report)
        self.assertEqual((item['ids'],item['note']),([23],'failed'))


class SeriesTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace as NS
        from unittest.mock import Mock
        import ast
        path = Path(__file__).resolve().parents[1] / 'XYZ.tab/Model.panel/WallOpenings.pushbutton/script.py'
        code = ast.parse(path.read_text(encoding='utf8'))
        code.body = [fn for fn in code.body if isinstance(fn, ast.FunctionDef)
                     and fn.name in ('run_series', 'create_area')]
        self.ui, self.api, self.db = Mock(), Mock(), Mock()
        self.api.place.side_effect = lambda doc, view, rows, sym, opt: rows
        self.tx = self.db.Transaction.return_value
        self.tx.Start.return_value = self.tx.GetStatus.return_value = self.db.TransactionStatus.Started
        self.tx.Commit.return_value = self.db.TransactionStatus.Committed
        self.box = NS(Min=1, Max=2)
        self.opts = dict(G.DEFAULTS, symbol=object(), all_slabs=True)
        self.ui.Selection.PickObject.side_effect = InterruptedError
        scope = dict(TITLE='Opening', ObjectType=NS(Element=1), ObjectSnapTypes=NS(**{'None':0}), PickBoxStyle=NS(Crossing=1), unicode=str,
                     OperationCanceledException=InterruptedError, H=self.api, DB=self.db)
        exec(compile(code, str(path), 'exec'), scope)
        self.run_series = scope['run_series']

    def series(self, picks, reports):
        self.ui.Selection.PickBox.side_effect = picks
        self.api.scan.side_effect = reports
        self.run_series('doc', self.ui, 'view', self.opts)

    @staticmethod
    def report(*states):
        return dict(rows=[dict(status=s, note='collision') for s in states], foreign=[], warnings=[])

    def test_double_escape_before_first_pick(self):
        self.series([InterruptedError, InterruptedError], [])
        self.api.scan.assert_not_called()
        self.db.Transaction.assert_not_called()

    def test_success_resets_first_escape_and_reuses_settings(self):
        self.ui.Selection.PickObject.side_effect = ['tag', InterruptedError]
        self.ui.Selection.PickPoint.return_value='point'
        self.series([self.box, InterruptedError, self.box, InterruptedError],
                    [self.report('new','review'), self.report('new','new')])
        self.assertEqual(self.ui.Selection.PickBox.call_count, 4)
        self.api.move_tag.assert_called_once_with('doc','view',self.api.opening_tag.return_value,'point',self.opts)
        self.assertEqual(self.tx.Commit.call_count, 2)
        self.assertEqual(self.tx.Dispose.call_count, 2)
        self.assertEqual(self.ui.RefreshActiveView.call_count, 3)
        self.assertEqual([len(c.args[2]) for c in self.api.place.call_args_list], [1,2])
        for call in self.api.place.call_args_list:
            self.assertIs(call.args[-1], self.opts)

    def test_cancel_move_and_wrong_element_resume_without_edit(self):
        self.ui.Selection.PickObject.side_effect=['wall','tag',InterruptedError]
        self.api.opening_tag.side_effect=[ValueError('wrong'), 'tag']
        self.ui.Selection.PickPoint.side_effect=InterruptedError
        self.series([InterruptedError,InterruptedError,self.box,InterruptedError],[self.report('new')])
        self.api.move_tag.assert_not_called()
        self.tx.Commit.assert_called_once()

    def test_empty_duplicate_and_bad_boxes_continue_without_writes(self):
        self.series([self.box]*4 + [InterruptedError]*2,
                    [self.report(), self.report('exists','conflict'), ValueError('bad box'), self.report('new')])
        self.assertEqual(self.api.scan.call_count, 4)
        self.assertEqual(self.tx.Start.call_count, 1)
        self.assertEqual(self.tx.Commit.call_count, 1)
        self.ui.RefreshActiveView.assert_called_once()

    def test_update_does_not_create_new_tag_and_second_box_is_noop(self):
        self.opts['tag_symbol']='type'
        self.api.update_openings.return_value=[]
        update=self.report('update')
        update['rows'][0].update(existing_id=17,absorb=[18])
        self.series([self.box,self.box,InterruptedError],[update,self.report('exists')])
        self.api.update_openings.assert_called_once()
        self.api.place.assert_not_called()
        self.api.tag_openings.assert_not_called()
        self.tx.Commit.assert_called_once()
        self.ui.RefreshActiveView.assert_called_once()

    def test_failed_parent_update_does_not_place_child_inside_old_opening(self):
        report=self.report('update','new','new')
        parent,child,other=report['rows']
        parent.update(existing_id=11,absorb=[],split_count=2)
        child.update(split_from=11)
        def fail(*args):
            parent.update(status='conflict')
            return []
        self.api.update_openings.side_effect=fail
        self.series([self.box,InterruptedError],[report])
        self.assertEqual(self.api.place.call_args.args[2],[other])
        self.assertEqual(child['status'],'conflict')
        self.tx.Commit.assert_called_once()

    def test_partial_placement_rolls_back_only_current_area(self):
        self.api.place.side_effect = [[object()], []]
        with self.assertRaises(ValueError):
            self.series([self.box, self.box], [self.report('new'), self.report('new')])
        self.tx.Commit.assert_called_once()
        self.tx.RollBack.assert_called_once()
        self.assertEqual(self.tx.Dispose.call_count, 2)


if __name__ == '__main__':
    unittest.main()
