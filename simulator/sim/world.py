"""
The town map as plain data plus geometry queries (no graphics here).

Coordinates: x = east, z = north, metres. Heading in degrees clockwise
from north (0 = north/+z, 90 = east/+x).

Layout
------
              (0,700) hill road dead end
                 |
                 |  <- hill (10 % slopes, crest 8 m)
                 |
   (0,400)-----(200,400)-----(400,400)
      |            |             |
   (0,200)-----(200,200)-----(400,200)
      |            |             |
   (0,0)-------(200,0)-------(400,0)
                                 |
                                 |  <- long straight training road
                                 |
                          parking lot (x 372..448, z -692..-600)
"""
import math
import random
from collections import deque

from . import config

ROAD_W = 9.0            # two lanes of 4.5 m
LANE_W = ROAD_W / 2
HALF = ROAD_W / 2
LANE_OFFSET = 2.25      # lane centre from road centre line
STOP_BACK = HALF + 4.5  # stop line distance from junction centre (zebra in between)

NODES = {
    'A1': (0, 0), 'B1': (200, 0), 'C1': (400, 0),
    'A2': (0, 200), 'B2': (200, 200), 'C2': (400, 200),
    'A3': (0, 400), 'B3': (200, 400), 'C3': (400, 400),
    'HILL_END': (0, 700),
    'LOT': (400, -600),
}
EDGES = [
    ('A1', 'B1'), ('B1', 'C1'), ('A2', 'B2'), ('B2', 'C2'), ('A3', 'B3'), ('B3', 'C3'),
    ('A1', 'A2'), ('A2', 'A3'), ('B1', 'B2'), ('B2', 'B3'), ('C1', 'C2'), ('C2', 'C3'),
    ('A3', 'HILL_END'), ('C1', 'LOT'),
]
# junctions with traffic lights and their phase offset (seconds)
SIGNALS = {'B1': 0.0, 'A2': 7.0, 'B2': 0.0, 'C2': 15.0, 'B3': 22.0}
DEAD_ENDS = {'HILL_END', 'LOT'}

LOT_RECT = (372.0, -692.0, 448.0, -600.0)       # x0, z0, x1, z1
BAY_W, BAY_D = 2.9, 5.6
BAY_Z0 = LOT_RECT[1] + 0.4                       # bays along the south edge
BAY_XS = [378.0 + i * BAY_W for i in range(22)]  # bay left edges
TARGET_BAY = 11
PARKED_BAYS = [2, 3, 5, 8, 9, 10, 12, 13, 16, 19]   # bays with parked cars

HILL_X = 0.0
HILL_PROFILE = [(400, 0.0), (460, 0.0), (540, 8.0), (600, 8.0), (680, 0.0), (700, 0.0)]


def adjacency():
    adj = {n: [] for n in NODES}
    for a, b in EDGES:
        adj[a].append(b)
        adj[b].append(a)
    return adj


ADJ = adjacency()


def node_degree(n):
    return len(ADJ[n])


# ----------------------------------------------------------------- geometry
def road_rects():
    """Axis-aligned rectangles (x0, z0, x1, z1) of every road segment."""
    rects = []
    for a, b in EDGES:
        (ax, az), (bx, bz) = NODES[a], NODES[b]
        if ax == bx:
            rects.append((ax - HALF, min(az, bz), ax + HALF, max(az, bz)))
        else:
            rects.append((min(ax, bx), az - HALF, max(ax, bx), az + HALF))
    return rects


ROAD_RECTS = road_rects()


def junction_box(n, margin=0.0):
    x, z = NODES[n]
    h = HALF + margin
    return (x - h, z - h, x + h, z + h)


def in_rect(x, z, r):
    return r[0] <= x <= r[2] and r[1] <= z <= r[3]


KERB_R = 5.0     # rounded kerb radius at junction corners


def road_dirs(n):
    """Unit directions (dx, dz) of the roads leaving node n."""
    out = []
    nx, nz = NODES[n]
    for m in ADJ[n]:
        mx, mz = NODES[m]
        L = math.dist((nx, nz), (mx, mz))
        out.append((round((mx - nx) / L), round((mz - nz) / L)))
    return out


def fillets():
    """Rounded corners: (centre x, centre z, square rect) for each junction corner."""
    out = []
    for n in NODES:
        if n in DEAD_ENDS:
            continue
        dirs = road_dirs(n)
        nx, nz = NODES[n]
        for sx in (-1, 1):
            for sz in (-1, 1):
                if (sx, 0) in dirs and (0, sz) in dirs:
                    x0, x1 = sorted((nx + sx * HALF, nx + sx * (HALF + KERB_R)))
                    z0, z1 = sorted((nz + sz * HALF, nz + sz * (HALF + KERB_R)))
                    out.append((nx + sx * (HALF + KERB_R), nz + sz * (HALF + KERB_R), (x0, z0, x1, z1)))
    return out


FILLETS = fillets()


def on_paved(x, z):
    if in_rect(x, z, LOT_RECT):
        return True
    for cx, cz, r in FILLETS:
        if in_rect(x, z, r) and math.hypot(x - cx, z - cz) > KERB_R:
            return True
    for r in ROAD_RECTS:
        if in_rect(x, z, r):
            return True
    for n in NODES:
        if n not in DEAD_ENDS and in_rect(x, z, junction_box(n)):
            return True
    # dead ends get a small turning circle
    for n in DEAD_ENDS:
        if n == 'LOT':
            continue
        nx, nz = NODES[n]
        if math.hypot(x - nx, z - nz) < 9.0:
            return True
    return False


def junction_at(x, z, margin=0.0):
    for n in NODES:
        if n in DEAD_ENDS:
            continue
        if node_degree(n) >= 2 and in_rect(x, z, junction_box(n, margin)):
            return n
    return None


def segment_at(x, z):
    """Return (a, b) of the road segment containing the point, or None."""
    for (a, b), r in zip(EDGES, ROAD_RECTS):
        if in_rect(x, z, r):
            return a, b
    return None


def heading_vec(heading):
    h = math.radians(heading)
    return math.sin(h), math.cos(h)


def lane_offset(x, z, heading):
    """
    Signed distance (m) of the point from the road centre line, measured to
    the driver's RIGHT for the direction the car is travelling.
    Returns (offset, (a, b)) or (None, None) if not on a road segment.
    """
    seg = segment_at(x, z)
    if not seg:
        return None, None
    (ax, az), (bx, bz) = NODES[seg[0]], NODES[seg[1]]
    dx, dz = bx - ax, bz - az
    L = math.hypot(dx, dz)
    dx, dz = dx / L, dz / L
    hx, hz = heading_vec(heading)
    if hx * dx + hz * dz < 0:
        dx, dz = -dx, -dz
    rx, rz = dz, -dx          # right-hand normal of travel direction
    return (x - ax) * rx + (z - az) * rz, seg


def correct_side_sign():
    """Sign of the lane offset for the correct lane (-1 = left of centre)."""
    return -1 if config.DRIVE_ON_LEFT else 1


def height_at(x, z):
    if abs(x - HILL_X) > HALF + 3 or z < HILL_PROFILE[0][0] or z > HILL_PROFILE[-1][0]:
        return 0.0
    for (z0, h0), (z1, h1) in zip(HILL_PROFILE, HILL_PROFILE[1:]):
        if z0 <= z <= z1:
            t = (z - z0) / (z1 - z0)
            t = t * t * (3 - 2 * t) if h0 != h1 else t      # smooth the knees
            return h0 + (h1 - h0) * t
    return 0.0


def grade_at(x, z, heading):
    hx, hz = heading_vec(heading)
    d = 0.6
    return (height_at(x + hx * d, z + hz * d) - height_at(x - hx * d, z - hz * d)) / (2 * d)


def bay_rect(i):
    x0 = BAY_XS[i]
    return (x0, BAY_Z0, x0 + BAY_W, BAY_Z0 + BAY_D)


# ---------------------------------------------------------------- buildings
def building_rects(seed=7):
    """Random buildings inside each town block (kept off the pavements)."""
    rnd = random.Random(seed)
    out = []
    blocks = [(0, 0), (200, 0), (0, 200), (200, 200)]
    for bx, bz in blocks:
        x0, z0, x1, z1 = bx + HALF + 6, bz + HALF + 6, bx + 200 - HALF - 6, bz + 200 - HALF - 6
        # a ring of buildings along the block edges, open courtyard in the middle
        x = x0
        while x < x1 - 10:
            w = rnd.uniform(14, 28)
            d = rnd.uniform(12, 22)
            w = min(w, x1 - x)
            out.append((x, z0, x + w - 2, z0 + d, rnd.uniform(6, 30)))
            out.append((x, z1 - d, x + w - 2, z1, rnd.uniform(6, 30)))
            x += w
        z = z0 + 24
        while z < z1 - 30:
            h = rnd.uniform(14, 26)
            h = min(h, z1 - 24 - z)
            d = rnd.uniform(12, 20)
            out.append((x0, z, x0 + d, z + h - 2, rnd.uniform(6, 25)))
            out.append((x1 - d, z, x1, z + h - 2, rnd.uniform(6, 25)))
            z += h
    return out


BUILDINGS = building_rects()


def hits_building(x, z):
    for b in BUILDINGS:
        if b[0] <= x <= b[2] and b[1] <= z <= b[3]:
            return True
    return False


# ------------------------------------------------------------ traffic lights
class TrafficLights:
    CYCLE = 34.0
    # phase: N-S green 0-13, amber 13-16, all red 16-17, E-W green 17-30, amber 30-33, all red 33-34

    def __init__(self):
        self.t = 0.0

    def update(self, dt):
        self.t += dt

    def state(self, node, axis):
        """axis 'ns' or 'ew' -> 'green' | 'amber' | 'red'."""
        if node not in SIGNALS:
            return None
        p = (self.t + SIGNALS[node]) % self.CYCLE
        if axis == 'ew':
            p = (p - 17.0) % self.CYCLE
        if p < 13:
            return 'green'
        if p < 16:
            return 'amber'
        return 'red'


def axis_of(heading):
    hx, hz = heading_vec(heading)
    return 'ns' if abs(hz) >= abs(hx) else 'ew'


# --------------------------------------------------------------- navigation
def shortest_path(start, goal, banned_first=None):
    """BFS over the road graph (distances are similar enough)."""
    if start == goal:
        return [start]
    q = deque([[start]])
    seen = {start}
    best = None
    while q:
        path = q.popleft()
        for nb in ADJ[path[-1]]:
            if len(path) == 1 and nb == banned_first:
                continue
            if nb in seen:
                continue
            p = path + [nb]
            if nb == goal:
                best = p
                q.clear()
                break
            seen.add(nb)
            q.append(p)
    return best


def path_length(path):
    return sum(math.dist(NODES[a], NODES[b]) for a, b in zip(path, path[1:]))


def turn_kind(prev, node, nxt):
    """'left' | 'right' | 'straight' | 'u-turn' for prev->node->nxt."""
    (px, pz), (nx, nz), (qx, qz) = NODES[prev], NODES[node], NODES[nxt]
    a1 = math.degrees(math.atan2(nx - px, nz - pz))
    a2 = math.degrees(math.atan2(qx - nx, qz - nz))
    d = (a2 - a1 + 540) % 360 - 180
    if abs(d) < 30:
        return 'straight'
    if abs(d) > 150:
        return 'u-turn'
    return 'right' if d > 0 else 'left'


def heading_between(a, b):
    (ax, az), (bx, bz) = NODES[a], NODES[b]
    return math.degrees(math.atan2(bx - ax, bz - az)) % 360


def lane_point(a, b, dist_from_a):
    """Point in the correct lane on segment a->b, dist metres from a."""
    (ax, az), (bx, bz) = NODES[a], NODES[b]
    L = math.dist((ax, az), (bx, bz))
    dx, dz = (bx - ax) / L, (bz - az) / L
    rx, rz = dz, -dx
    off = LANE_OFFSET * correct_side_sign()
    return ax + dx * dist_from_a + rx * off, az + dz * dist_from_a + rz * off


def stop_line_pos(node, from_node):
    """Centre of the stop line on the approach from `from_node`."""
    (nx, nz), (fx, fz) = NODES[node], NODES[from_node]
    L = math.dist((nx, nz), (fx, fz))
    dx, dz = (nx - fx) / L, (nz - fz) / L      # travel direction
    rx, rz = dz, -dx
    off = LANE_OFFSET * correct_side_sign()
    back = STOP_BACK
    return nx - dx * back + rx * off, nz - dz * back + rz * off, (dx, dz)
