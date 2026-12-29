# -*- coding: utf-8 -*-
"""Preliminary db check, one unit with two top bearing rails only.
This idealization is available only if the housing spans both rails and the
projection of the assumed centre of gravity is strictly between their axes.
"""
from __future__ import unicode_literals
from . import beam_loads


def analyze(parts,load_kg,x,y,body_l,body_w,frame_kg,scale=1.):
    rails=sorted((p for p in parts if p['role']=='cross'),key=lambda p:p['x'])
    beams=sorted((p for p in parts if p['role']=='long'),key=lambda p:p['y'])
    feet=[p for p in parts if p['role']=='base']
    if (len(rails)!=2 or len(beams)!=2 or len(feet)!=4 or
            any(p['key']!='upper' for p in rails) or any(p['key']!='lower' for p in beams)):
        return None
    x0,x1=min(p['x'] for p in feet),max(p['x'] for p in feet)
    y0,y1=beams[0]['y'],beams[1]['y']
    a,b=rails[0]['x'],rails[1]['x']
    if (not x0<a<x<b<x1 or not y0<y<y1 or a<x-body_l*.5 or b>x+body_l*.5 or
            min(body_l,body_w,load_kg)<=0.):
        return None
    length,width=x1-x0,y1-y0
    kg_m=beam_loads.PROFILES[2][1]
    fixed=[p['span']*kg_m*scale/1000. for p in rails+beams]
    local=frame_kg-sum(fixed)
    if local<0.:return None
    def solve(mass):
        out=[]
        def one(p,span,forces,dead):
            rows=[dict(id=str(j+1),mode=3,x1=pos,force=force) for j,(pos,force) in enumerate(forces) if force>0.]
            r=beam_loads.study(rows,span,profile=2,distributed_kg=dead)
            label=('Т. ' if p['role']=='cross' else 'Б. ')+str(p['display_number'])
            stress=r['stress_mpa']
            sag=r['max_abs_deflection_mm']
            out.append(dict(label=label,span=span,sag=sag,stress=stress,limit=span/200.,
                            ratio=max(stress/160.,sag*200./span),kg=r['applied_kn']/beam_loads.G))
            return [fy for fx,fy in r['end_reactions_kn']]
        # The two rails under the equipment receive vertical forces by moment balance.
        at=[one(p,width,[(y-y0,mass*share*beam_loads.G)],fixed[i])
            for i,(p,share) in enumerate(zip(rails,((b-x)/(b-a),(x-a)/(b-a))))]
        ends=[one(p,length,[(rail['x']-x0,at[j][side]) for j,rail in enumerate(rails)],fixed[2+side])
              for side,p in enumerate(beams)]
        return out,[local*.25+ends[int(p['y']>0)][int(p['x']>0)]/beam_loads.G for p in feet]
    checks,values=solve(load_kg)
    _,empty=solve(0.)
    # For this determinate two-rail system all service forces grow monotonically.
    def peak(mass):
        return max(solve(mass)[0],key=lambda r:r['ratio'])
    at_load=max(checks,key=lambda r:r['ratio'])
    lo,hi=0.,max(1.,load_kg)
    if peak(0.)['ratio']<1.:
        while peak(hi)['ratio']<1.:
            hi*=2.
            if hi>1.e6:return None
        for _ in range(19):
            v=(lo+hi)*.5
            if peak(v)['ratio']>1.:hi=v
            else:lo=v
    limiter=peak(lo)
    reason='прогиб' if limiter['sag']/limiter['limit']>=limiter['stress']/160. else 'изгиб'
    return dict(checks=checks,values=values,empty=empty,limit=lo,peak=at_load,
                name=limiter['label'],reason=reason)
