# -*- coding: utf-8 -*-
"""Run: python test_beam.py. Also runs without unittest in IronPython 2.7."""
import math
import os
import sys
import unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import beam


def check(value, expected, tolerance=1e-8):
    if not abs(value - expected) <= tolerance * max(1.0, abs(expected)):
        raise AssertionError((value, expected, tolerance))


def _gauss(matrix, rhs):
    a = [list(row) + [q] for row, q in zip(matrix, rhs)]
    for i in range(len(a)):
        k = max(range(i, len(a)), key=lambda j: abs(a[j][i]))
        a[i], a[k] = a[k], a[i]
        scale = a[i][i]
        a[i] = [v / scale for v in a[i]]
        for k in range(len(a)):
            if k != i:
                a[k] = [v - a[k][i] * w for v, w in zip(a[k], a[i])]
    return [row[-1] for row in a]


def _fem(load, left, right, reach, rise, area, inertia, tie, udl, loc, span, extras):
    # Independent displacement method: planar extensible frame elements
    # with three DOFs per node (right, up, counterclockwise) and truss ties.
    ei = 200.0 * inertia
    qd = udl / 1000.0
    xs = sorted(set([0.0, reach, loc[0], loc[1], span - reach, span]
                    + [p for p, force in extras]))
    size = len(xs) * 3
    k = [[0.0] * size for _ in range(size)]
    f = [0.0] * size
    for p in loc:
        f[3 * xs.index(p) + 1] -= 0.5 * load
    for p, force in extras:
        f[3 * xs.index(p) + 1] -= force
    for i in range(len(xs) - 1):
        a = i * 3
        h = xs[i + 1] - xs[i]
        ea = 200.0 * area / h
        f[a+1] -= qd * h / 2.0
        f[a+2] -= qd * h**2 / 12.0
        f[a+4] -= qd * h / 2.0
        f[a+5] += qd * h**2 / 12.0
        k[a][a] += ea
        k[a+3][a+3] += ea
        k[a][a+3] -= ea
        k[a+3][a] -= ea
        b = [[12., 6.*h, -12., 6.*h],
             [6.*h, 4.*h*h, -6.*h, 2.*h*h],
             [-12., -6.*h, 12., -6.*h],
             [6.*h, 2.*h*h, -6.*h, 4.*h*h]]
        dofs = [a + 1, a + 2, a + 4, a + 5]
        for j, r in enumerate(dofs):
            for m, c in enumerate(dofs):
                k[r][c] += b[j][m] * ei / h**3
    ell = math.hypot(reach, rise)
    ties = [(left, reach, reach / ell), (right, span - reach, -reach / ell)]
    for enabled, x, a in ties:
        if enabled:
            axis = [a, -rise / ell]
            i = 3 * xs.index(x)
            for u in range(2):
                for v in range(2):
                    k[i+u][i+v] += (200.*tie) / ell * axis[u] * axis[v]
    free = [i for i in range(size) if i not in (0, 1, size-3, size-2)]
    sol = _gauss([[k[r][c] for c in free] for r in free], [f[r] for r in free])
    d = [0.0] * size
    for i, u in zip(free, sol):
        d[i] = u
    reactions = [sum(a*b for a, b in zip(row, d)) - force
                 for row, force in zip(k, f)]
    tension = []
    for enabled, x, a in ties:
        i = 3 * xs.index(x)
        tension.append((200.*tie) / ell * (d[i]*a - d[i+1]*rise/ell) if enabled else 0.0)

    def evaluate(x, side):
        for i, end in enumerate(xs[1:]):
            if x < end or (side == 'left' and x == end):
                break
        h = xs[i+1] - xs[i]
        r = (x - xs[i]) / h
        u, y, theta, U, Y, phi = d[3*i:3*i+6]
        # Hermite polynomial y(r) = y + h theta r + b r^2 + c r^3
        b = 3.*(Y-y) - h*(2.*theta + phi)
        c = 2.*(y-Y) + h*(theta + phi)
        deflection = -(y + r * (h*theta + r * (b + c*r)))
        moment = (2.*b + 6.*c*r) * (ei/1000.) / h**2
        q = 6.*c * ei / h**3
        n = (U-u) * (200.*area) / h
        # Add the exact quartic particular solution of the clamped
        # segment under uniform load to the nodal interpolation.
        deflection += qd * (x-xs[i])**2 * (xs[i+1]-x)**2 / (24.*ei)
        moment -= qd*h**2 * (1.-6.*r+6.*r*r) / 12000.
        q += qd*h*(0.5-r)
        return deflection, moment, q, n
    return (reactions[:2], reactions[-3:-1]), tension, evaluate


def test_fem(load=1.3, area=500., inertia=500000., tie=80., q=0., loc=(750., 1610.), span=2300., extras=()):
    for enabled in ((False, False), (True, False), (False, True), (True, True)):
        for reach, rise in ((450., 400.), (loc[0], 400.), (span-loc[1], 200.),
                            (750., 800.), (span/2.0, 550.), (250., 150.)):
            args = (load, enabled[0], enabled[1], reach, rise)
            out = beam.solve(*args, area_mm2=area, inertia_mm4=inertia,
                             tie_mm2=tie, q_kn_m=q, load_x=loc, span_mm=span,
                             extra_loads=extras)
            reactions, tension, evaluate = _fem(*(args + (area, inertia, tie, q, loc, span, extras)))
            for i in range(2):
                check(out['tie_kn'][i], tension[i])
                for j in range(2):
                    check(out['end_reactions_kn'][i][j], reactions[i][j])
            for side in ('left', 'right'):
                for x in [0., reach, loc[0], loc[1], span-reach, span,
                          142.5, 879., 1380., 1867., span - 125.] + [p for p, f in extras]:
                    vals = beam.at(out, x, side)
                    for key, expected in zip(('deflection_mm', 'm_knm', 'q_kn', 'n_kn'),
                                             evaluate(x, side)):
                        check(vals[key], expected)
            xmax = out['peak_deflection_mm_at_mm']
            w = out['max_abs_deflection_mm']
            check(abs(evaluate(xmax, 'left')[0]), w)
            for j in range(231):
                if abs(evaluate(j * span / 230., 'left')[0]) > w + 1e-8:
                    raise AssertionError('Missed deflection extremum')
            check(evaluate(xmax-.001, 'left')[0], evaluate(xmax+.001, 'left')[0])


def test_balance():
    for a, h in ((450, 400), (700, 400), (750, 800), (530, 170)):
        for l, r in ((0, 0), (1, 0), (0, 1), (1, 1)):
            for q in (0., .0409077):
                b = beam.solve(0.63765, l, r, a, h, q_kn_m=q)
                lower = b['end_reactions_kn']
                upper = b['upper_reactions_kn']
                f = lower + upper
                check(sum(p[0] for p in f), 0.0)
                check(sum(p[1] for p in f), 0.63765 + 2.3*q)
                check((lower[1][1] + upper[1][1]) * 2300.
                      - h * (upper[0][0] + upper[1][0]),
                      0.63765 * 1180. + 2.3*q * 1150.)
                check(beam.at(b, 2300.)['m_knm'], 0.)
                check(beam.at(b, 0.)['m_knm'], 0.)
                for x in set(t[0] for t in b['actions']):
                    left, right = beam.at(b, x, 'left'), beam.at(b, x, 'right')
                    check(left['m_knm'], right['m_knm'])
                    check(left['deflection_mm'], right['deflection_mm'])
                    check(right['q_kn'] - left['q_kn'],
                          sum(t[2] for t in b['actions'] if t[0] == x))
                    check(left['n_kn'] - right['n_kn'],
                          sum(t[1] for t in b['actions'] if t[0] == x))


def test_limits():
    b = beam.solve(left=False, right=False, load_kn=0., q_kn_m=1., limit_mm=3.)
    check(b['max_abs_deflection_mm'], 5. * .001 * 2300.**4 / (384. * 1.0e8))
    check(b['max_abs_m_knm'], 2.3**2 / 8.)
    check(b['peak_deflection_mm_at_mm'], 1150.)
    check(b['peak_m_knm_at_mm'], 1150.)
    assert b['load_at_deflection_kn'] is None
    b = beam.solve(limit_mm=2.)
    check(beam.solve(b['load_at_deflection_kn'])['max_abs_deflection_mm'], 2.)
    check(b['max_abs_m_knm'], .0759302404)
    check(b['max_abs_deflection_mm'], .19129091077)
    check(b['peak_deflection_mm_at_mm'], 1140.864877924)
    check(b['uplift_kn'][0], .16873386756)
    check(b['uplift_kn'][1], .16040261125)
    for kwargs in (dict(span_mm=1610.), dict(reach=0.), dict(reach=1160.), dict(load_kn=-1.),
                   dict(rise=0.), dict(area_mm2=0.), dict(inertia_mm4=-1.),
                   dict(tie_mm2=0.), dict(q_kn_m=-1.), dict(limit_mm=0.)):
        try:
            beam.solve(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError(kwargs)


def test_weight():
    test_fem(.88, 350., 499000., 60., .041, (660., 2010.), 2790.)
    test_fem(.63765, 483., 306900., 80., .0409077, (655.5, 1704.5))
    test_fem(.63765, 483., 306900., 80., .0409077)


def test_extra():
    # Bridge with a central downward force supplied solely as extra loads.
    P = 1.65
    b = beam.solve(0., False, False, extra_loads=[(1150., .65), (1150., 1.)],
                   limit_mm=3.)
    check(b['max_abs_deflection_mm'], P * 2300.**3 / (48. * 1.0e8))
    check(b['max_abs_m_knm'], P * 2.3 / 4.)
    check(b['max_abs_q_kn'], P / 2.)
    check(b['peak_deflection_mm_at_mm'], 1150.)
    check(b['total_load_kn'], P)
    assert b['load_at_deflection_kn'] is None
    # Coincident loads and one rod, mirrored with one opposite rod.
    for left, right in ((1, 0), (0, 1), (0, 0), (1, 1)):
        e = [(450., .2), (1850., .3), (450., .1), (700., .07), (700., 0.)]
        b = beam.solve(.8, left, right, q_kn_m=.03, extra_loads=e)
        check(b['total_load_kn'], .8 + .67 + .03*2.3)
        f = b['end_reactions_kn'] + b['upper_reactions_kn']
        check(sum(v for u, v in f), b['total_load_kn'])
        check(sum(u for u, v in f), 0.)
        check(2300.*(f[1][1]+f[3][1])-400.*(f[2][0]+f[3][0]),
              .8*1180.+.03*2.3*1150.+sum(x*p for x, p in e))
        check(beam.at(b, 450., 'right')['q_kn'] - beam.at(b, 450., 'left')['q_kn'],
              f[2][1] - .3)
    test_fem(.88, 350., 499000., 60., .041, (660., 2010.), 2790.,
             ((2010., .125), (420., .21), (1070., .4), (420., .1)))
    test_fem(0., 483., 306900., 80., .0409077,
             extras=((750., .57), (450., .3), (1610., .25), (1850., .19)))
    for e in [[(0., .2)], [(2300., .4)], [(150., -.1)], [(600., 0.)]]:
        try:
            beam.solve(0., extra_loads=e)
        except ValueError:
            pass
        else:
            raise AssertionError(e)


class Mechanics(unittest.TestCase):
    def test_independent_element_solution(self):
        test_fem()

    def test_equilibrium(self):
        test_balance()

    def test_validation(self):
        test_limits()

    def test_beam_weight(self):
        test_weight()

    def test_independent_hangers(self):
        test_extra()


if __name__ == '__main__':
    unittest.main()
