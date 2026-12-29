# -*- coding: utf-8 -*-
"""Teaching model for a single beam. Compatible with IronPython 2.7 and CPython.

Euler-Bernoulli flexure, linear axial elasticity, small displacements. Both
beam ends pinned to fixed points (x and y restrained, rotations free). Two
equal downward point loads share load_kn. Other point loads are independent.
Optional tension-only rods connect
the beam to fixed wall points above its ends. A supplied uniform load can represent self weight. No pre-tension,
connection slip, local effects, buckling, torsion, dynamics or safety factors.
An assumed downward end reaction means the end must be held against uplift.
The load at a specified deflection is NOT a structural capacity.

solve() returns plain data. Use at(result, x_mm, 'left' or 'right') for the
one-sided internal forces on the beam. At the ends the interior side is used.
Reactions are forces ON the structure, positive right/up, in kN. Tension,
sagging moment and downward displacement are positive. Q = dM/dx.
"""
import math

L = 2300.0                 # mm
LOAD_X = (750.0, 1610.0)   # mm from left
E = 200.0                  # kN/mm2


def _number(value, name):
    v = float(value)
    if math.isnan(v) or math.isinf(v):
        raise ValueError(name + " must be finite")
    return v


def _flex(x, p, ei, L):
    # Downward displacement at x due to a downward unit load at p.
    a, b = min(x, p), L - max(x, p)
    return a * b * (L * L - a * a - b * b) / (6.0 * ei * L)


def _slope(x, p, ei, L):
    if x <= p:
        a, b, sign = x, L - p, 1
    else:
        a, b, sign = L - x, p, -1
    return sign * b * (L * L - b * b - 3.0 * a * a) / (6.0 * ei * L)


def _axial(x, p, ea, L):
    return min(x, p) * (L - max(x, p)) / (ea * L)


def _udl(x, q, ei, L):
    return q * x * (L**3 - 2*L*x*x + x**3) / (24.0*ei)


def _tensions(enabled, positions, nx, ny, length, q, ei, ea, et, points, L):
    # Force method. G*T = b. If a rod would compress,
    # remove it and solve the remaining compatibility equation again.
    g = [[ny * ny * _flex(x, p, ei, L) + nx[i] * nx[j] * _axial(x, p, ea, L)
          + (length / et if i == j else 0.0)
          for j, p in enumerate(positions)] for i, x in enumerate(positions)]
    b = [ny * (sum(force * _flex(x, p, ei, L) for p, force in points)
               + _udl(x, q, ei, L)) for x in positions]
    a, d, c = g[0][0], g[1][1], g[0][1]
    if enabled[0] and enabled[1]:
        det = a * d - c * c
        if det <= 0.0:
            raise ValueError("Degenerate rod system")
        t0 = (b[0] * d - b[1] * c) / det
        t1 = (b[1] * a - b[0] * c) / det
        if t0 > 0.0 and t1 > 0.0:
            return [t0, t1]
        if t0 <= 0.0 and t1 <= 0.0:
            raise ValueError("Incompatible tension solution")
        return [0.0, b[1] / d] if t0 <= 0.0 else [b[0] / a, 0.0]
    return [b[0] / a if enabled[0] else 0.0, b[1] / d if enabled[1] else 0.0]


def at(result, x_mm, side="right"):
    """Read Q, N, M and deflection on the specified side of a section."""
    L = result["span_mm"]
    x = _number(x_mm, "x_mm")
    if side not in ("left", "right") or not 0.0 <= x <= L:
        raise ValueError("Use side='left' or 'right' and 0 <= x_mm <= L")
    include = x == 0.0 or (side == "right" and x < L)
    h, q = result["end_reactions_kn"][0]
    udl = result["q_kn_m"] / 1000.0
    ei = E * result["inertia_mm4"]
    m, w = q*x - 0.5*udl*x*x, _udl(x, udl, ei, L)
    q -= udl*x
    for p, fx, fy in result["actions"]:
        w -= fy * _flex(x, p, ei, L)
        if p < x or (include and p == x):
            h += fx
            q += fy
            m += fy * (x - p)
    return dict(x_mm=x, m_knm=m / 1000.0, q_kn=q, n_kn=-h, deflection_mm=w)


def _roots(a, b, c):
    # Stable quadratic roots for slopes on a unit length interval.
    if abs(a) <= 1e-14 * max(abs(b), abs(c)):
        return [-c / b] if b else []
    disc = b * b - 4.0 * a * c
    if disc < 0:
        return []
    q = -0.5 * (b + math.copysign(math.sqrt(disc), b))
    return [q / a, c / q] if q else [0.0]


def _extrema(result, breaks):
    L = result["span_mm"]
    xs = set(breaks)
    ei = E * result["inertia_mm4"]
    q = result["q_kn_m"] / 1000.0
    for x, end in zip(breaks, breaks[1:]):
        row = at(result, x)
        slope = (q * (L**3 - 6.0*L*x*x + 4.0*x**3) / 24.0
                 - ei * sum(fy * _slope(x, p, ei, L) for p, fx, fy in result["actions"]))
        dx = end - x
        m, v = 1000.0 * row["m_knm"], row["q_kn"]
        # M = m + v*z - q*z^2/2. Extremum of M at Q = 0.
        if q and 0.0 < v / q < dx:
            xs.add(x + v / q)
        # EI*w'' = -M. Split at inflections. The slope is monotone
        # on each resulting interval, so bisection locates every extremum.
        roots = _roots(-0.5*q*dx*dx, v*dx, m)
        cuts = [0.0] + sorted(t*dx for t in roots if 0.0 < t < 1.0) + [dx]

        def derivative(z):
            return slope + z*(-m + z*(-0.5*v + z*q/6.0))

        for lo, hi in zip(cuts, cuts[1:]):
            yl, yh = derivative(lo), derivative(hi)
            if yl == 0.0:
                xs.add(x + lo)
            if yl * yh >= 0.0:
                continue
            for _ in range(54):
                mid = (lo + hi) / 2.0
                if derivative(mid)*yl > 0.0:
                    lo = mid
                else:
                    hi = mid
            xs.add(x + (lo + hi) / 2.0)
    return sorted(xs)


def solve(load_kn=1.0, left=True, right=True, reach=450.0, rise=400.0,
          limit_mm=None, area_mm2=500.0, inertia_mm4=500000.0, tie_mm2=80.0,
          q_kn_m=0.0, load_x=LOAD_X, span_mm=L, extra_loads=(), pin_offset=0.):
    """Solve for total downward equipment load on ONE beam. Lengths in mm.

    load_x contains absolute x positions in mm measured from the left end.
    extra_loads is a sequence of (x_mm, downward_kN) point loads. Their x
    coordinates need not be sorted and coincident forces add. load_kn excludes
    both extra_loads and the uniform load. total_load_kn includes all three.
    q_kn_m is additional downward uniform load, e.g. beam self weight.
    load_at_deflection_kn is returned only for the main pair alone.

    Paired outputs use left, right order. end_reactions_kn and
    upper_reactions_kn each contain two (Fx, Fy) pairs. actions lists
    (x_mm, Fx, Fy) external point forces ON the beam excluding end reactions.
    sections contains both sides at every force jump and every interior
    deflection extremum. Add at() calls for smooth deflection plots.
    """
    L = _number(span_mm, "span_mm")
    loads = tuple(_number(p, "load_x") for p in load_x)
    if len(loads) != 2 or not (0 < loads[0] <= loads[1] < L):
        raise ValueError("Require two sorted load positions on the open span")
    load = _number(load_kn, "load_kn")
    extras = tuple((_number(x, "extra x_mm"), _number(f, "extra kN"))
                   for x, f in extra_loads)
    if any(not (0.0 < x < L) or f < 0.0 for x, f in extras):
        raise ValueError("Require 0 < extra x_mm < span_mm, extra kN >= 0")
    a = _number(reach, "reach")
    h = _number(rise, "rise")
    area = _number(area_mm2, "area_mm2")
    inertia = _number(inertia_mm4, "inertia_mm4")
    tie = _number(tie_mm2, "tie_mm2")
    q = _number(q_kn_m, "q_kn_m") / 1000.0
    total = load + sum(f for x, f in extras) + q * L
    if min(area, inertia, tie) <= 0 or q < 0 or load < 0 or total <= 0:
        raise ValueError("Check section properties and downward loads")
    if not 0.0 < a <= L / 2.0 or h <= 0.0:
        raise ValueError("Require 0 < reach <= span_mm/2, rise > 0")
    if limit_mm is not None:
        limit_mm = _number(limit_mm, "limit_mm")
        if limit_mm <= 0.0:
            raise ValueError("limit_mm must be positive")
    run = a-_number(pin_offset, 'pin offset')
    if not 0. < run <= a:
        raise ValueError('Check tie pin offset')
    length = math.hypot(run, h)
    nx, ny = (-run / length, run / length), h / length
    pos = (a, L - a)
    enabled = (bool(left), bool(right))
    points = [(x, 0.5*load) for x in loads if load > 0.0]
    points.extend((x, f) for x, f in extras if f > 0.0)
    t = _tensions(enabled, pos, nx, ny, length, q,
                  E * inertia, E * area, E * tie, points, L)
    upper = [(nx[i] * t[i], ny * t[i]) for i in range(2)]
    actions = [(x, 0.0, -f) for x, f in points]
    for i, x in enumerate(pos):
        if enabled[i] and t[i] > 0.0:
            actions.append((x, upper[i][0], upper[i][1]))
    actions.sort()
    ends = []
    for end in (L, 0.0):
        ends.append(tuple((q*L/2.0 if j == 2 else 0.0)
                          - sum(row[j] * abs(end - row[0]) / L
                               for row in actions) for j in (1, 2)))
    result = dict(extra_loads=extras, total_load_kn=total,
                  load_kn=load, left=enabled[0], right=enabled[1],
                  reach=a, rise=h, pin_offset=pin_offset, tie_kn=t, upper_reactions_kn=upper,
                  end_reactions_kn=ends, actions=actions,
                  area_mm2=area, inertia_mm4=inertia, tie_mm2=tie,
                  span_mm=L, q_kn_m=1000.0*q, load_x=loads,
                  uplift_kn=[max(0.0, -v) for u, v in ends])
    breaks = sorted(set([0.0, L] + [x for x, u, v in actions]))
    sections = []
    for x in _extrema(result, breaks):
        if x != 0.0:
            sections.append(at(result, x, "left"))
        if x != L and (x == 0.0 or x in breaks):
            sections.append(at(result, x, "right"))
    result["sections"] = sections
    for qty in ("m_knm", "q_kn", "n_kn", "deflection_mm"):
        peak = max(sections, key=lambda row: abs(row[qty]))
        result["max_abs_" + qty] = abs(peak[qty])
        result["peak_" + qty + "_at_mm"] = peak["x_mm"]
    result["limit_mm"] = limit_mm
    result["load_at_deflection_kn"] = (
        None if limit_mm is None or q > 0.0 or extras else
        load * limit_mm / result["max_abs_deflection_mm"])
    return result
