"""Simple AI traffic: cars that keep their lane, obey lights and queue."""
import math
import random

from . import world as W

CRUISE = 30 / 3.6
TURN_SPEED = 4.5


class AICar:
    def __init__(self, a, b, s, rnd):
        self.rnd = rnd
        self.a, self.b = a, b
        self.s = s                  # distance along a->b
        self.speed = CRUISE * rnd.uniform(0.7, 1.0)
        self.cruise = CRUISE * rnd.uniform(0.8, 1.1)
        self.turn = None            # (p0, p1, p2, t, length, next_node)
        self.next = self._choose_next()
        self.x = self.z = 0.0
        self.heading = 0.0
        self.color_index = rnd.randrange(8)
        self.brake_light = False
        self._place()

    # ---------------------------------------------------------------- helpers
    def _seg_len(self):
        return math.dist(W.NODES[self.a], W.NODES[self.b])

    def _place(self):
        if self.turn:
            (p0, p1, p2, t, L, _) = self.turn
            u = 1 - t
            self.x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
            self.z = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
            dx = 2 * u * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0])
            dz = 2 * u * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1])
            if abs(dx) + abs(dz) > 1e-6:
                self.heading = math.degrees(math.atan2(dx, dz)) % 360
        else:
            self.x, self.z = W.lane_point(self.a, self.b, self.s)
            self.heading = W.heading_between(self.a, self.b)

    def _choose_next(self):
        options = [n for n in W.ADJ[self.b] if n != self.a and n not in W.DEAD_ENDS]
        if not options:
            options = [self.a]
        return self.rnd.choice(options)

    def _start_turn(self):
        nxt = self.next
        L = self._seg_len()
        p0 = W.lane_point(self.a, self.b, L - W.HALF)
        p2 = W.lane_point(self.b, nxt, W.HALF)
        (ax, az), (bx, bz) = W.NODES[self.a], W.NODES[self.b]
        d1 = ((bx - ax) / L, (bz - az) / L)
        k = (p2[0] - p0[0]) * d1[0] + (p2[1] - p0[1]) * d1[1]
        p1 = (p0[0] + d1[0] * k, p0[1] + d1[1] * k)
        if W.turn_kind(self.a, self.b, nxt) == 'straight':
            p1 = ((p0[0] + p2[0]) / 2, (p0[1] + p2[1]) / 2)
        length = math.dist(p0, p1) + math.dist(p1, p2)
        self.turn = (p0, p1, p2, 0.0, max(length, 1.0), nxt)

    # ----------------------------------------------------------------- update
    def update(self, dt, lights, others):
        target = self.cruise
        if self.turn:
            target = TURN_SPEED if W.turn_kind(self.a, self.b, self.turn[5]) != 'straight' else self.cruise
        else:
            L = self._seg_len()
            to_junction = L - W.STOP_BACK - 2.2 - self.s   # front bumper to stop line
            st = lights.state(self.b, W.axis_of(W.heading_between(self.a, self.b)))
            if st in ('red', 'amber') and to_junction > -0.5:
                if st == 'red' or to_junction > 10:
                    target = min(target, max(0.0, to_junction * 0.6))
            if to_junction < 25 and W.turn_kind(self.a, self.b, self.next) != 'straight':
                target = min(target, max(TURN_SPEED + 1, to_junction * 0.4 + TURN_SPEED))
        # don't hit what is in front (other AI cars and the player)
        hx, hz = W.heading_vec(self.heading)
        for o in others:
            if o is self:
                continue
            ox, oz = o if isinstance(o, tuple) else (o.x, o.z)
            rx, rz = ox - self.x, oz - self.z
            f = rx * hx + rz * hz
            lat = abs(rx * hz - rz * hx)
            if 0 < f < 20 and lat < 2.4:
                target = min(target, max(0.0, (f - 6.5) * 0.7))
        acc = 2.0 if target > self.speed else -6.0
        self.speed += acc * dt
        if (acc > 0 and self.speed > target) or (acc < 0 and self.speed < target):
            self.speed = target
        self.brake_light = acc < 0 and self.speed < self.cruise - 0.5

        step = self.speed * dt
        if self.turn:
            p0, p1, p2, t, L, nxt = self.turn
            t += step / L
            if t >= 1.0:
                self.a, self.b = self.b, nxt
                self.s = W.HALF + (t - 1.0) * L
                self.turn = None
                self.next = self._choose_next()
            else:
                self.turn = (p0, p1, p2, t, L, nxt)
        else:
            self.s += step
            if self.s >= self._seg_len() - W.HALF:
                self._start_turn()
        self._place()


class Traffic:
    def __init__(self, count, avoid_xz, seed=3):
        self.rnd = random.Random(seed)
        self.cars = []
        edges = [e for e in W.EDGES if e[0] not in W.DEAD_ENDS and e[1] not in W.DEAD_ENDS]
        tries = 0
        while len(self.cars) < count and tries < 500:
            tries += 1
            a, b = self.rnd.choice(edges)
            if self.rnd.random() < 0.5:
                a, b = b, a
            L = math.dist(W.NODES[a], W.NODES[b])
            s = self.rnd.uniform(15, L - 30)
            car = AICar(a, b, s, self.rnd)
            if math.dist((car.x, car.z), avoid_xz) < 70:
                continue
            if any(math.dist((car.x, car.z), (c.x, c.z)) < 15 for c in self.cars):
                continue
            self.cars.append(car)

    def update(self, dt, lights, player_xz):
        others = self.cars + [player_xz]
        for c in self.cars:
            c.update(dt, lights, others)

    def collides(self, px, pz, pheading):
        """Rough car-vs-car test: two circles per car."""
        def circles(x, z, h):
            hx, hz = W.heading_vec(h)
            return [(x + hx * 1.2, z + hz * 1.2), (x - hx * 1.2, z - hz * 1.2)]
        mine = circles(px, pz, pheading)
        for c in self.cars:
            for a in mine:
                for b in circles(c.x, c.z, c.heading):
                    if math.dist(a, b) < 1.85:
                        return c
        return None
