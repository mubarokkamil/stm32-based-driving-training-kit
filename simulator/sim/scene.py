"""
Builds the 3D town. Static geometry goes into a handful of merged, textured
meshes (one per material) so it renders fast; cars, traffic lights and signs
are separate entities because they move or change colour.
"""
import math
import os
import random

from ursina import Entity, Text, color, Vec3
from ursina.shaders import unlit_shader
from ursina.models.procedural.pipe import Pipe
from ursina.models.procedural.circle import Circle
from ursina.models.procedural.cylinder import Cylinder

from . import world as W
from .gfx import MeshBuilder, ensure_textures, load_texture

HERE = os.path.dirname(os.path.abspath(__file__))
TEX_DIR = os.path.join(os.path.dirname(HERE), 'assets', 'textures')

CAR_COLORS = [color.rgb(0.72, 0.06, 0.07), color.rgb(0.08, 0.22, 0.55), color.rgb(0.92, 0.92, 0.93),
              color.rgb(0.12, 0.12, 0.13), color.rgb(0.55, 0.57, 0.6), color.rgb(0.1, 0.38, 0.2),
              color.rgb(0.95, 0.72, 0.1), color.rgb(0.45, 0.25, 0.15)]
PAINT = (0.95, 0.95, 0.92, 1)
_tex_cache = {}


def tex(name):
    if name not in _tex_cache:
        ensure_textures(TEX_DIR)
        _tex_cache[name] = load_texture(os.path.join(TEX_DIR, name + '.png'))
    return _tex_cache[name]


def _emit(builder, texture=None, parent=None):
    if builder.empty():
        return None
    return Entity(parent=parent, model=builder.mesh(), texture=texture, color=color.white)


# --------------------------------------------------------------------- cars
def _car_profiles():
    body = [(-2.02, 0.30), (2.0, 0.30), (2.06, 0.52), (1.98, 0.74), (1.15, 0.90), (-1.55, 0.97),
            (-1.98, 0.92), (-2.06, 0.58)]
    glass = [(-1.86, 0.93), (1.12, 0.89), (0.30, 1.36), (-1.25, 1.40)]
    return body, glass


def _extrude(b, profile, half_w, col, taper=0.0):
    """Extrude a convex side profile (z, y) across the car width."""
    def P(side, z, y):
        w = half_w - taper * max(0.0, y - 0.6)
        return (side * w, y, z)
    cz = sum(p[0] for p in profile) / len(profile)
    cy = sum(p[1] for p in profile) / len(profile)
    n = len(profile)
    for side in (-1, 1):
        for i in range(n):
            a, c = profile[i], profile[(i + 1) % n]
            b.quad([P(side, cz, cy), P(side, *a), P(side, *c), P(side, *c)], col, outward=(side, 0, 0))
    for i in range(n):
        a, c = profile[i], profile[(i + 1) % n]
        mz, my = (a[0] + c[0]) / 2 - cz, (a[1] + c[1]) / 2 - cy
        b.quad([P(-1, *a), P(1, *a), P(1, *c), P(-1, *c)], col, outward=(0, my, mz))


class CarModel(Entity):
    """Low-poly hatchback. Origin = ground under the car centre, facing +z."""
    def __init__(self, body_color, **kw):
        super().__init__(**kw)
        bc = (body_color.r, body_color.g, body_color.b, 1)
        dark = (0.07, 0.07, 0.08, 1)
        body, glass = _car_profiles()
        mb = MeshBuilder()
        _extrude(mb, body, 0.87, bc, taper=0.12)
        # bumpers, sills, grille, number plates, mirrors, wheel arches
        mb.box(-0.88, 0.28, 1.95, 0.88, 0.48, 2.1, (0.12, 0.12, 0.13, 1))
        mb.box(-0.88, 0.28, -2.1, 0.88, 0.50, -1.97, (0.12, 0.12, 0.13, 1))
        mb.box(-0.5, 0.52, 2.04, 0.5, 0.64, 2.06, (0.05, 0.05, 0.06, 1))
        mb.box(-0.26, 0.33, 2.1, 0.26, 0.45, 2.12, (0.95, 0.95, 0.95, 1))
        mb.box(-0.26, 0.55, -2.07, 0.26, 0.67, -2.05, (0.92, 0.92, 0.88, 1))
        mb.box(-0.89, 0.30, -1.0, 0.89, 0.38, 1.0, dark)
        for s in (-1, 1):
            for z in (1.28, -1.28):
                mb.box(min(s * 0.80, s * 0.885), 0.3, z - 0.42, max(s * 0.80, s * 0.885), 0.72, z + 0.42, dark)
        self.body = Entity(parent=self, model=mb.mesh(), color=color.white)
        gb = MeshBuilder()
        _extrude(gb, glass, 0.76, (0.16, 0.2, 0.26, 1), taper=0.22)
        rb = MeshBuilder()
        rb.box(-0.67, 1.38, -1.28, 0.67, 1.44, 0.32, bc)
        rb.box(-0.79, 0.93, -0.25, -0.73, 1.38, -0.12, bc)
        rb.box(0.73, 0.93, -0.25, 0.79, 1.38, -0.12, bc)
        for s in (-1, 1):     # door mirrors (hidden in cockpit view)
            rb.box(min(s * 0.86, s * 0.99), 0.95, 0.86, max(s * 0.86, s * 0.99), 1.05, 0.98, bc)
        self.cabin_parts = [Entity(parent=self, model=gb.mesh(), color=color.white),
                            Entity(parent=self, model=rb.mesh(), color=color.white)]
        # wheels: pivot (steering) -> wheel (rolling)
        self.wheels, self.front_pivots = [], []
        tyre = Cylinder(14, radius=0.31, height=0.22, direction=(1, 0, 0))
        rim = Cylinder(10, radius=0.19, height=0.235, direction=(1, 0, 0))
        for sx in (-0.78, 0.78):
            for sz in (1.28, -1.28):
                piv = Entity(parent=self, position=(sx, 0.31, sz))
                w = Entity(parent=piv)
                Entity(parent=w, model=tyre, color=color.rgb(0.06, 0.06, 0.06), x=-0.11)
                Entity(parent=w, model=rim, color=color.rgb(0.62, 0.63, 0.66), x=-0.1175)
                Entity(parent=w, model='cube', color=color.rgb(0.35, 0.35, 0.37), scale=(0.24, 0.05, 0.3))
                self.wheels.append(w)
                if sz > 0:
                    self.front_pivots.append(piv)
        self.spin = 0.0
        for sx in (-0.62, 0.62):
            Entity(parent=self, model='cube', color=color.rgb(1, 1, 0.9), position=(sx, 0.72, 2.0), scale=(0.38, 0.13, 0.08))
        self.brake_lights = [Entity(parent=self, model='cube', color=color.rgb(0.45, 0.02, 0.02),
                                    position=(sx, 0.78, -2.02), scale=(0.34, 0.14, 0.06)) for sx in (-0.62, 0.62)]
        self.reverse_light = Entity(parent=self, model='cube', color=color.rgb(0.55, 0.55, 0.55),
                                    position=(0.3, 0.62, -2.05), scale=(0.14, 0.07, 0.04))
        amber_off = color.rgb(0.45, 0.25, 0.0)
        self.ind = {
            'left': [Entity(parent=self, model='cube', color=amber_off, position=(-0.84, 0.7, z), scale=(0.08, 0.1, 0.16)) for z in (1.92, -1.94)],
            'right': [Entity(parent=self, model='cube', color=amber_off, position=(0.84, 0.7, z), scale=(0.08, 0.1, 0.16)) for z in (1.92, -1.94)],
        }

    def set_lights(self, braking=False, reversing=False, left=False, right=False):
        bc = color.rgb(1, 0.12, 0.1) if braking else color.rgb(0.45, 0.02, 0.02)
        for e in self.brake_lights:
            e.color = bc
        self.reverse_light.color = color.white if reversing else color.rgb(0.55, 0.55, 0.55)
        for side, on in (('left', left), ('right', right)):
            for e in self.ind[side]:
                e.color = color.rgb(1, 0.62, 0) if on else color.rgb(0.45, 0.25, 0.0)

    def animate(self, speed, steer, dt):
        self.spin = (self.spin + math.degrees(speed / 0.31) * dt) % 360
        for w in self.wheels:
            w.rotation_x = self.spin
        for p in self.front_pivots:
            p.rotation_y = steer * 30

    def place(self, x, y, z, heading, pitch=0.0):
        self.position = (x, y, z)
        self.rotation = (-pitch, heading, 0)


# ------------------------------------------------------------ traffic lights
class TrafficLightHead:
    def __init__(self, node, approach_from):
        sx, sz, (dx, dz) = W.stop_line_pos(node, approach_from)
        side = W.correct_side_sign()
        rx, rz = dz, -dx
        off = (W.HALF + 0.8 - W.LANE_OFFSET)
        px, pz = sx + rx * off * side, sz + rz * off * side
        heading = math.degrees(math.atan2(dx, dz))
        root = Entity(position=(px, 0, pz), rotation_y=heading + 180)
        Entity(parent=root, model='cube', color=color.rgb(0.25, 0.26, 0.27), position=(0, 1.75, 0), scale=(0.14, 3.5, 0.14))
        Entity(parent=root, model='cube', color=color.rgb(0.08, 0.08, 0.09), position=(0, 3.35, 0.05), scale=(0.42, 1.15, 0.3))
        Entity(parent=root, model='cube', color=color.rgb(0.95, 0.95, 0.95), position=(0, 3.35, -0.11), scale=(0.56, 1.3, 0.02))
        self.lamps = {}
        for name, y in (('red', 3.72), ('amber', 3.35), ('green', 2.98)):
            self.lamps[name] = Entity(parent=root, model='sphere', position=(0, y, 0.2), scale=(0.26, 0.26, 0.1), color=color.black)
            Entity(parent=root, model='cube', color=color.rgb(0.05, 0.05, 0.05), position=(0, y + 0.13, 0.27), scale=(0.3, 0.03, 0.16))
        self.node = node
        self.axis = W.axis_of(heading)
        self.root = root
        self._state = None

    def update(self, lights):
        st = lights.state(self.node, self.axis)
        if st == self._state:
            return
        self._state = st
        on = {'red': color.rgb(1.4, 0.15, 0.08), 'amber': color.rgb(1.4, 0.8, 0), 'green': color.rgb(0.15, 1.4, 0.4)}
        off = {'red': color.rgb(0.22, 0.03, 0.03), 'amber': color.rgb(0.22, 0.15, 0.02), 'green': color.rgb(0.03, 0.18, 0.06)}
        for k, e in self.lamps.items():
            e.color = on[k] if k == st else off[k]


# ---------------------------------------------------------------- the town
def _blob(b, cx, cy, cz, r, col, rnd, rings=5, segs=7):
    """Low-poly lumpy sphere (tree crowns)."""
    pts = []
    for i in range(rings + 1):
        th = math.pi * i / rings
        row = []
        for j in range(segs):
            ph = 2 * math.pi * j / segs
            k = r * rnd.uniform(0.85, 1.12) if 0 < i < rings else r
            row.append((cx + k * math.sin(th) * math.cos(ph), cy + k * math.cos(th) * 0.85, cz + k * math.sin(th) * math.sin(ph)))
        pts.append(row)
    for i in range(rings):
        for j in range(segs):
            a, bb = pts[i][j], pts[i][(j + 1) % segs]
            c, d = pts[i + 1][(j + 1) % segs], pts[i + 1][j]
            mid = ((a[0] + c[0]) / 2 - cx, (a[1] + c[1]) / 2 - cy, (a[2] + c[2]) / 2 - cz)
            shade = 0.85 + 0.25 * (mid[1] / r)
            b.quad([a, bb, c, d], (col[0] * shade, col[1] * shade, col[2] * shade, 1), outward=mid)


def _fan(b, cx, cz, y, r, a0, a1, col, steps=10, tile=2.4):
    for i in range(steps):
        t0 = a0 + (a1 - a0) * i / steps
        t1 = a0 + (a1 - a0) * (i + 1) / steps
        p = [(cx, y, cz), (cx + r * math.cos(t0), y, cz + r * math.sin(t0)),
             (cx + r * math.cos(t1), y, cz + r * math.sin(t1))]
        p.append(p[2])
        b.quad(p, col, [(q[0] / tile, q[2] / tile) for q in p], outward=(0, 1, 0))


def build_world(lesson):
    rnd = random.Random(11)
    asphalt, paint, pave, conc, grass = (MeshBuilder() for _ in range(5))
    res, office, plain = MeshBuilder(), MeshBuilder(), MeshBuilder()
    Y_ROAD, Y_PAINT, Y_PAVE = 0.0, 0.012, 0.14

    grass.ground_quad(-1300, -1500, 1700, 1500, -0.03, tile=7.0)

    # roads (the hill road is built separately below)
    for (x0, z0, x1, z1), (a, b) in zip(W.ROAD_RECTS, W.EDGES):
        if 'HILL_END' in (a, b):
            continue
        asphalt.ground_quad(x0, z0, x1, z1, Y_ROAD, tile=6.0)
    for n in W.NODES:
        if n in W.DEAD_ENDS:
            continue
        x, z = W.NODES[n]
        asphalt.ground_quad(x - W.HALF, z - W.HALF, x + W.HALF, z + W.HALF, Y_ROAD + 0.001, tile=6.0)

    # hill road: continuous strip that follows the height profile
    zA = W.NODES['A3'][1] + W.HALF
    zE = W.NODES['HILL_END'][1]
    zs = [zA + i * 2.0 for i in range(int((zE - zA) / 2.0) + 1)]
    hx = W.HILL_X
    for z0, z1 in zip(zs, zs[1:]):
        h0, h1 = W.height_at(hx, z0), W.height_at(hx, z1)
        pitch = math.degrees(math.atan2(h1 - h0, z1 - z0))
        q = [(hx - W.HALF, h0, z0), (hx + W.HALF, h0, z0), (hx + W.HALF, h1, z1), (hx - W.HALF, h1, z1)]
        asphalt.quad(q, uvs=[(p[0] / 6, p[2] / 6) for p in q], outward=(0, 1, 0))
        for s in (-1, 1):
            xi, xo = hx + s * W.HALF, hx + s * (W.HALF + 3.2)
            top = [(xi, h0 + Y_PAVE, z0), (xo, h0 + Y_PAVE, z0), (xo, h1 + Y_PAVE, z1), (xi, h1 + Y_PAVE, z1)]
            pave.quad(top, uvs=[(p[0] / 2.4, p[2] / 2.4) for p in top], outward=(0, 1, 0))
            conc.quad([(xi, h0, z0), (xi, h0 + Y_PAVE, z0), (xi, h1 + Y_PAVE, z1), (xi, h1, z1)], outward=(-s, 0, 0))
            spread = 1.8     # grassy embankment down to the fields
            g = [(xo, h0 + Y_PAVE, z0), (xo + s * (h0 * spread + 0.5), -0.03, z0),
                 (xo + s * (h1 * spread + 0.5), -0.03, z1), (xo, h1 + Y_PAVE, z1)]
            grass.quad(g, uvs=[(p[0] / 7, p[2] / 7) for p in g], outward=(s, 1, 0))
            paint.oriented_box(hx + s * (W.HALF - 0.35), (h0 + h1) / 2 + Y_PAINT, (z0 + z1) / 2, 0.12, 0.01, 2.02, 0, PAINT, pitch=pitch)
        if int(z0) % 9 < 2:
            paint.oriented_box(hx, (h0 + h1) / 2 + Y_PAINT, (z0 + z1) / 2, 0.15, 0.01, 2.0, 0, PAINT, pitch=pitch)
    hxE, hzE = W.NODES['HILL_END']
    _fan(asphalt, hxE, hzE, Y_ROAD, 9.0, 0, 2 * math.pi, (1, 1, 1, 1), steps=24, tile=6.0)
    for i in range(7):
        c = (0.85, 0.1, 0.1, 1) if i % 2 else (0.95, 0.95, 0.95, 1)
        plain.box(hxE - 7 + i * 2, 0, hzE + 9.2, hxE - 5 + i * 2, 1.0, hzE + 9.5, c)

    # lane markings, pavements, kerbs and street lamps
    for a, b in W.EDGES:
        if 'HILL_END' in (a, b):
            continue
        (ax, az), (bx, bz) = W.NODES[a], W.NODES[b]
        L = math.dist((ax, az), (bx, bz))
        dx, dz = (bx - ax) / L, (bz - az) / L

        def rect_along(s0, s1, lat0, lat1, y, builder, tile=4.0, col=(1, 1, 1, 1)):
            pts = [(ax + dx * s + dz * lt, az + dz * s - dx * lt) for s, lt in ((s0, lat0), (s1, lat1))]
            x0, x1 = sorted((pts[0][0], pts[1][0]))
            z0, z1 = sorted((pts[0][1], pts[1][1]))
            builder.ground_quad(x0, z0, x1, z1, y, col, tile=tile)
            return x0, z0, x1, z1

        start = 0 if a in W.DEAD_ENDS else W.STOP_BACK + 0.5
        end = L - (0 if b in W.DEAD_ENDS else W.STOP_BACK + 0.5)
        s = start
        while s < end - 3:
            near = s < start + 25 or s > end - 28
            rect_along(s, s + 3.05, -0.075, 0.075, Y_PAINT, paint, col=PAINT)
            s += 3.0 if near else 9.0
        s0 = W.HALF if a not in W.DEAD_ENDS else 0
        s1 = L - (W.HALF if b not in W.DEAD_ENDS else 0)
        for side in (-1, 1):
            lat = side * (W.HALF - 0.35)
            rect_along(s0, s1, lat - 0.06, lat + 0.06, Y_PAINT, paint, col=PAINT)
        p0 = 0 if a in W.DEAD_ENDS else W.HALF + W.KERB_R
        p1 = L - (0 if b in W.DEAD_ENDS else W.HALF + W.KERB_R)
        for side in (-1, 1):
            li, lo = side * W.HALF, side * (W.HALF + 3.2)
            x0, z0, x1, z1 = rect_along(p0, p1, min(li, lo), max(li, lo), Y_PAVE, pave, tile=2.4)
            conc.box(x0, -0.02, z0, x1, Y_PAVE, z1, (0.8, 0.8, 0.78, 1), tile=1.0, top=False)
            sl, k = p0 + 12, 0
            while sl < p1 - 5:
                if (k + (0 if side > 0 else 1)) % 2 == 0:
                    lx = ax + dx * sl + dz * side * (W.HALF + 2.7)
                    lz = az + dz * sl - dx * side * (W.HALF + 2.7)
                    pole = (0.3, 0.31, 0.33, 1)
                    plain.box(lx - 0.08, 0, lz - 0.08, lx + 0.08, 7.2, lz + 0.08, pole)
                    ix, iz = -dz * side * 1.4, dx * side * 1.4
                    plain.box(min(lx, lx + ix) - 0.05, 7.1, min(lz, lz + iz) - 0.05,
                              max(lx, lx + ix) + 0.05, 7.2, max(lz, lz + iz) + 0.05, pole)
                    plain.box(lx + ix - 0.25, 6.95, lz + iz - 0.25, lx + ix + 0.25, 7.12, lz + iz + 0.25, (0.85, 0.85, 0.8, 1))
                k += 1
                sl += 30

    # junction kerbs: rounded corners, straight pavement where no road leaves
    for n in W.NODES:
        if n in W.DEAD_ENDS:
            continue
        nx, nz = W.NODES[n]
        dirs = W.road_dirs(n)
        for (dx, dz) in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (dx, dz) in dirs:
                continue
            span = W.HALF + W.KERB_R
            if dx:
                xa, xb = sorted((nx + dx * W.HALF, nx + dx * (W.HALF + 3.2)))
                za, zb = nz - span, nz + span
            else:
                za, zb = sorted((nz + dz * W.HALF, nz + dz * (W.HALF + 3.2)))
                xa, xb = nx - span, nx + span
            pave.ground_quad(xa, za, xb, zb, Y_PAVE, tile=2.4)
            conc.box(xa, -0.02, za, xb, Y_PAVE, zb, (0.8, 0.8, 0.78, 1), tile=1.0, top=False)
    for cx, cz, (x0, z0, x1, z1) in W.FILLETS:
        asphalt.ground_quad(x0, z0, x1, z1, Y_ROAD + 0.001, tile=6.0)
        sx = -1 if cx > (x0 + x1) / 2 else 1
        sz = -1 if cz > (z0 + z1) / 2 else 1
        a0 = math.atan2(0, sx)
        a1 = math.atan2(sz, 0)
        if abs(a1 - a0) > math.pi:
            a1 += 2 * math.pi if a1 < a0 else -2 * math.pi
        _fan(pave, cx, cz, Y_PAVE, W.KERB_R, a0, a1, (1, 1, 1, 1))
        steps = 10
        for i in range(steps):     # curved kerb face
            t0 = a0 + (a1 - a0) * i / steps
            t1 = a0 + (a1 - a0) * (i + 1) / steps
            q0 = (cx + W.KERB_R * math.cos(t0), cz + W.KERB_R * math.sin(t0))
            q1 = (cx + W.KERB_R * math.cos(t1), cz + W.KERB_R * math.sin(t1))
            mid = ((q0[0] + q1[0]) / 2 - cx, 0, (q0[1] + q1[1]) / 2 - cz)
            conc.quad([(q0[0], -0.02, q0[1]), (q1[0], -0.02, q1[1]), (q1[0], Y_PAVE, q1[1]), (q0[0], Y_PAVE, q0[1])],
                      (0.8, 0.8, 0.78, 1), outward=mid)

    # stop lines + zebra crossings
    for n in W.NODES:
        if n in W.DEAD_ENDS or W.node_degree(n) < 3:
            continue
        nx, nz = W.NODES[n]
        for m in W.ADJ[n]:
            sx, sz, (dx, dz) = W.stop_line_pos(n, m)
            if abs(dx) > 0.5:
                paint.ground_quad(sx - 0.22, sz - W.LANE_W / 2, sx + 0.22, sz + W.LANE_W / 2, Y_PAINT, PAINT)
            else:
                paint.ground_quad(sx - W.LANE_W / 2, sz - 0.22, sx + W.LANE_W / 2, sz + 0.22, Y_PAINT, PAINT)
            if n in W.SIGNALS:
                for i in range(6):
                    off = -W.HALF + 0.75 + i * 1.5
                    cx = nx - dx * (W.HALF + 2.2) + dz * off
                    cz = nz - dz * (W.HALF + 2.2) - dx * off
                    if abs(dx) > 0.5:
                        paint.ground_quad(cx - 1.5, cz - 0.37, cx + 1.5, cz + 0.37, Y_PAINT, PAINT)
                    else:
                        paint.ground_quad(cx - 0.37, cz - 1.5, cx + 0.37, cz + 1.5, Y_PAINT, PAINT)

    # car park
    x0, z0, x1, z1 = W.LOT_RECT
    asphalt.ground_quad(x0, z0, x1, z1, Y_ROAD + 0.002, (0.95, 0.95, 0.97, 1), tile=6.0)
    for i in range(len(W.BAY_XS) + 1):
        bx = W.BAY_XS[0] + i * W.BAY_W
        paint.ground_quad(bx - 0.06, W.BAY_Z0, bx + 0.06, W.BAY_Z0 + W.BAY_D, Y_PAINT, PAINT)
    paint.ground_quad(W.BAY_XS[0], W.BAY_Z0 - 0.06, W.BAY_XS[0] + len(W.BAY_XS) * W.BAY_W, W.BAY_Z0 + 0.06, Y_PAINT, PAINT)
    wall = (0.62, 0.6, 0.56, 1)
    conc.box(x0 - 0.5, 0, z0, x0, 0.8, z1, wall, tile=2.0)
    conc.box(x1, 0, z0, x1 + 0.5, 0.8, z1, wall, tile=2.0)
    conc.box(x0 - 0.5, 0, z0 - 0.5, x1 + 0.5, 0.8, z0, wall, tile=2.0)
    for xa, xb in ((x0 - 0.5, 400 - W.HALF), (400 + W.HALF, x1 + 0.5)):
        conc.box(xa, 0, z1, xb, 0.8, z1 + 0.5, wall, tile=2.0)

    # buildings with window facades and roof parapets
    tints = [(1.0, 0.93, 0.82), (0.95, 0.78, 0.68), (1.0, 1.0, 0.97), (0.85, 0.9, 0.95),
             (0.98, 0.88, 0.7), (0.9, 0.85, 0.9), (0.8, 0.86, 0.78)]
    for (bx0, bz0, bx1, bz1, h) in W.BUILDINGS:
        h = round(h / 3.2) * 3.2 + 0.4
        is_office = h > 16 and rnd.random() < 0.45
        tint = (*(rnd.choice(tints) if not is_office else (0.9, 0.95, 1.0)), 1)
        (office if is_office else res).box(bx0, 0, bz0, bx1, h, bz1, tint, facade=(4.0, 3.2), top=False)
        conc.ground_quad(bx0, bz0, bx1, bz1, h, (0.62, 0.62, 0.62, 1), tile=4.0)
        for (a0, c0, a1, c1) in ((bx0, bz0, bx1, bz0 + 0.3), (bx0, bz1 - 0.3, bx1, bz1),
                                 (bx0, bz0, bx0 + 0.3, bz1), (bx1 - 0.3, bz0, bx1, bz1)):
            conc.box(a0, h, c0, a1, h + 0.7, c1, (0.75, 0.74, 0.72, 1), tile=2.0)
        if rnd.random() < 0.4:   # roof plant / water tank
            cx, cz = rnd.uniform(bx0 + 2, bx1 - 4), rnd.uniform(bz0 + 2, bz1 - 4)
            plain.box(cx, h, cz, cx + 2.2, h + 1.8, cz + 2.2, (0.55, 0.57, 0.6, 1))

    # trees
    def tree(x, z, big=1.0):
        y0 = W.height_at(x, z) if abs(x - W.HILL_X) < 14 else 0
        h = rnd.uniform(2.8, 4.2) * big
        plain.box(x - 0.15, y0, z - 0.15, x + 0.15, y0 + h + 0.6, z + 0.15, (0.36, 0.27, 0.18, 1))
        g = (0.20 + rnd.random() * 0.08, 0.42 + rnd.random() * 0.14, 0.16 + rnd.random() * 0.05)
        r = rnd.uniform(1.8, 2.6) * big
        _blob(plain, x, y0 + h + r * 0.6, z, r, g, rnd)
        if rnd.random() < 0.6:
            _blob(plain, x + rnd.uniform(-1, 1), y0 + h + r * 1.2, z + rnd.uniform(-1, 1), r * 0.7, g, rnd)
    for z in range(-560, -30, 22):
        tree(400 - W.HALF - 6, z + rnd.uniform(-3, 3))
        tree(400 + W.HALF + 6, z + rnd.uniform(-3, 3))
    for z in range(470, 690, 18):
        tree(W.HILL_X - W.HALF - 16, z)
        tree(W.HILL_X + W.HALF + 16, z)
    for bx, bz in ((0, 0), (200, 0), (0, 200), (200, 200)):
        for _ in range(10):
            tree(bx + rnd.uniform(55, 145), bz + rnd.uniform(55, 145), big=1.3)
    for _ in range(160):
        x, z = rnd.uniform(-350, 750), rnd.uniform(-800, 950)
        if not (-25 < x < 425 and -25 < z < 425) and not W.on_paved(x, z) and abs(x - 400) > 22 and abs(x) > 30:
            tree(x, z, big=rnd.uniform(0.9, 1.6))

    root = Entity()
    _emit(grass, tex('grass'), root)
    _emit(asphalt, tex('asphalt'), root)
    _emit(paint, None, root)
    _emit(pave, tex('pavement'), root)
    _emit(conc, tex('concrete'), root)
    _emit(res, tex('facade_res'), root)
    _emit(office, tex('facade_office'), root)
    _emit(plain, None, root)

    # target bay + parked cars
    if lesson.target_bay is not None:
        bx0, bz0, bx1, bz1 = W.bay_rect(lesson.target_bay)
        Entity(model='cube', color=color.rgba(0.1, 0.9, 0.2, 0.5), position=((bx0 + bx1) / 2, 0.02, (bz0 + bz1) / 2),
               scale=(bx1 - bx0 - 0.15, 0.01, bz1 - bz0 - 0.1))
    prnd = random.Random(5)
    for b in lesson.parked_bays:
        bx0, bz0, bx1, bz1 = W.bay_rect(b)
        c = CarModel(prnd.choice(CAR_COLORS))
        c.place((bx0 + bx1) / 2 + prnd.uniform(-0.15, 0.15), 0, (bz0 + bz1) / 2 + 0.2, prnd.choice((0, 180)) + prnd.uniform(-3, 3))

    # speed limit signs
    for (sx, sz, rot) in ((400 + W.HALF + 1.5, -60, 180), (-W.HALF - 1.5, 30, 0), (30, W.HALF + 1.5, 90),
                          (230, -W.HALF - 1.5, 90), (200 - W.HALF - 1.5, 30, 0)):
        r0 = Entity(position=(sx, 0, sz), rotation_y=rot)
        Entity(parent=r0, model='cube', color=color.rgb(0.5, 0.5, 0.52), position=(0, 1.1, 0), scale=(0.08, 2.2, 0.08))
        Entity(parent=r0, model='cube', color=color.rgb(0.45, 0.45, 0.47), position=(0, 2.5, 0.0), scale=(0.9, 0.9, 0.03))
        Entity(parent=r0, model=Circle(24), color=color.rgb(0.85, 0.05, 0.05), position=(0, 2.5, -0.06), scale=0.9, shader=unlit_shader)
        Entity(parent=r0, model=Circle(24), color=color.white, position=(0, 2.5, -0.07), scale=0.68, shader=unlit_shader)
        Text(parent=r0, text=str(lesson.speed_limit), color=color.black, position=(0, 2.5, -0.08),
             origin=(0, 0), scale=9, rotation_y=180, double_sided=True)

    heads = []
    for n in W.SIGNALS:
        for m in W.ADJ[n]:
            heads.append(TrafficLightHead(n, m))
    return heads


def build_steering_wheel(parent):
    wheel = Entity(parent=parent)
    ring = [Vec3(math.cos(a) * 0.19, math.sin(a) * 0.19, 0) for a in [i * math.pi / 12 for i in range(25)]]
    Entity(parent=wheel, model=Pipe(base_shape=Circle(8, radius=0.02), path=ring), color=color.rgb(0.32, 0.32, 0.34))
    Entity(parent=wheel, model='cube', color=color.rgb(0.38, 0.38, 0.4), scale=(0.36, 0.03, 0.02))
    Entity(parent=wheel, model='cube', color=color.rgb(0.38, 0.38, 0.4), position=(0, -0.09, 0), scale=(0.03, 0.18, 0.02))
    Entity(parent=wheel, model='cube', color=color.rgb(0.7, 0.1, 0.1), position=(0, 0.19, -0.01), scale=(0.025, 0.025, 0.025))
    return wheel
