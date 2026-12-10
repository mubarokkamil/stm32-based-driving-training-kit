"""
One driving session: the car, the town, traffic, the lesson in progress
and the examiner that marks faults. No graphics in here.
"""
import math

from . import config
from . import world as W
from .traffic import Traffic
from .vehicle import Vehicle

# key: (severity, short text, coaching tip)
FAULTS = {
    'stall': ('minor', 'Stalled the engine',
              'Lift the clutch slowly to the biting point (rpm dips, car wants to creep), '
              'hold it there, add a little gas, then release smoothly.'),
    'grind': ('minor', 'Changed gear without the clutch (crunch!)',
              'Push the clutch all the way down before every gear change.'),
    'harsh_brake': ('minor', 'Harsh braking',
                    'Look further ahead and brake progressively: gentle, firmer, then ease off before you stop.'),
    'speeding': ('serious', 'Exceeded the speed limit',
                 'Check the speedometer often and ease off the gas before you reach the limit.'),
    'lot_speed': ('minor', 'Too fast in the car park',
                  'In a car park, creep at walking pace using clutch control.'),
    'reverse_speed': ('minor', 'Reversing too fast',
                      'Reverse at walking pace: use the clutch at the biting point, little or no gas.'),
    'lane_drift': ('minor', 'Poor lane position (over the centre line)',
                   'Look far ahead to where you want to go; small, early steering corrections.'),
    'wrong_side': ('serious', 'Drove on the wrong side of the road',
                   'Keep LEFT' if config.DRIVE_ON_LEFT else 'Keep RIGHT'),
    'kerb': ('minor', 'Mounted the kerb / left the road',
             'Slow down before turns and start steering when your shoulders pass the corner kerb.'),
    'crash_building': ('dangerous', 'Crashed into a building',
                       'Slow down and keep your eyes on the road ahead.'),
    'crash_car': ('dangerous', 'Collision with another vehicle',
                  'Keep a 2-second gap to the car in front and check junctions before entering.'),
    'parked_car': ('serious', 'Hit a parked car',
                   'Go slower and use the rear view to judge the gap.'),
    'red_light': ('dangerous', 'Drove through a red light',
                  'On amber, stop if it is safe. On red, always stop before the white stop line.'),
    'stop_line': ('minor', 'Stopped over the stop line',
                  'Brake earlier and stop with the front of the car behind the white line.'),
    'no_signal': ('minor', 'Turned without signalling',
                  'Mirror, Signal, Manoeuvre: indicate before you slow down for a turn.'),
    'wrong_signal': ('minor', 'Signalled the wrong way',
                     'Double-check the direction before indicating.'),
    'signal_left_on': ('minor', 'Indicator left on after the turn',
                       'Cancel the indicator once you have straightened up.'),
    'turn_speed': ('minor', 'Took a turn too fast',
                   'Brake before the junction, change down to 2nd, turn at 10-20 km/h.'),
    'coasting': ('minor', 'Coasting (clutch down or neutral while moving)',
                 'Keep the car in gear with the clutch up; press the clutch only just before you stop or change gear.'),
    'over_rev': ('minor', 'Over-revving the engine',
                 'Change up earlier (about 2500-3000 rpm) and do not slip the clutch with lots of gas.'),
    'labouring': ('minor', 'Engine labouring (gear too high)',
                  'If the engine shudders below ~1000 rpm, change down a gear.'),
    'rollback': ('serious', 'Rolled backwards',
                 'Hold the car with the handbrake until you have found the biting point and added gas.'),
    'handbrake_drive': ('minor', 'Drove with the handbrake on',
                        'Release the handbrake once you have found the biting point.'),
    'no_seatbelt': ('serious', 'Drove without the seatbelt',
                    'Seatbelt on before you start the engine. Every time.'),
    'off_route': ('minor', 'Did not follow the directions',
                  'Listen for the instruction early and get into position before the junction.'),
}
POINTS = {'minor': 3, 'serious': 10, 'dangerous': 20}


class Session:
    def __init__(self, lesson, beginner=False, easy=False):
        self.lesson = lesson
        self.easy = easy and not lesson.manual_only
        self._dir = 1                      # easy mode: +1 drive, -1 reverse
        self._brake_hold = 0.0
        self._brake_latch = False
        # beginner mode: the car works the clutch itself (not in the clutch lessons)
        self.auto_clutch = (beginner and not lesson.manual_only) or self.easy
        self._lever = None
        self._shift = None
        self._auto_e = 0.0
        self.car = Vehicle()
        self.lights = W.TrafficLights()
        sp = lesson.spawn
        self.car.reset(sp['x'], sp['z'], sp['heading'], engine_on=sp.get('engine_on', True),
                       gear=sp.get('gear', 0), handbrake=sp.get('handbrake', True))
        self.car.y = W.height_at(sp['x'], sp['z'])
        self.traffic = Traffic(lesson.traffic, (sp['x'], sp['z'])) if lesson.traffic else None
        self.time = 0.0
        self.seatbelt = sp.get('seatbelt', True) or self.easy
        self.indicator = None              # 'left' | 'right' | None
        self.horn = False
        self.faults = []                   # (time, key)
        self.messages = []                 # (text, kind) for the UI to show
        self.sounds = []                   # sound cue names for the UI
        self.finished = False
        self.result = None
        self.step_index = 0
        self.step_time = 0.0
        self.step_flag_time = 0.0
        self.ind_last_on = {'left': -99.0, 'right': -99.0}
        self._cool = {}
        self._timers = {}
        self._junction = None
        self._jentry = None
        self._stopline_d = {}
        self._crossed = None
        self._last_valid = (self.car.x, self.car.z, self.car.heading)
        self._rollback_dist = 0.0
        self._last_turn_exit = None
        self.lane_err_sum = 0.0
        self.lane_err_n = 0
        self.red_stops = 0
        self._red_stopped_at = set()
        self.max_kmh = 0.0
        self.route = list(lesson.route) if lesson.route else None
        self.route_k = 1
        self.paused = False
        lesson.on_start(self)
        self._announce_step()

    # ------------------------------------------------------------------ utils
    def say(self, text, kind='info'):
        self.messages.append((text, kind))

    def fault(self, key, cooldown=6.0):
        if not self.lesson.rule_enabled(key):
            return
        if self.auto_clutch and key in ('stall', 'grind', 'coasting', 'labouring'):
            return
        if self.time - self._cool.get(key, -99) < cooldown:
            return
        self._cool[key] = self.time
        self.faults.append((self.time, key))
        sev, text, _tip = FAULTS[key]
        self.say(f'{sev.upper()} FAULT: {text}', sev)
        self.sounds.append('fault')

    def timer(self, name, condition, dt):
        """Seconds a condition has been continuously true."""
        if condition:
            self._timers[name] = self._timers.get(name, 0.0) + dt
        else:
            self._timers[name] = 0.0
        return self._timers[name]

    def corners(self, x=None, z=None, heading=None, half_len=2.0, half_w=0.85):
        x = self.car.x if x is None else x
        z = self.car.z if z is None else z
        hx, hz = W.heading_vec(self.car.heading if heading is None else heading)
        rx, rz = hz, -hx
        return [(x + hx * f + rx * s, z + hz * f + rz * s)
                for f in (half_len, -half_len) for s in (half_w, -half_w)]

    def in_lot(self):
        return W.in_rect(self.car.x, self.car.z, W.LOT_RECT)

    def counts(self):
        c = {'minor': 0, 'serious': 0, 'dangerous': 0}
        for _, k in self.faults:
            c[FAULTS[k][0]] += 1
        return c

    def score(self):
        return max(0, 100 - sum(POINTS[FAULTS[k][0]] for _, k in self.faults))

    @property
    def step(self):
        steps = self.lesson.steps
        return steps[self.step_index] if self.step_index < len(steps) else None

    def instruction(self):
        st = self.step
        if st is None:
            return ''
        return st.text(self) if callable(st.text) else st.text

    def _announce_step(self):
        st = self.step
        if st:
            self.say(self.instruction(), 'instruction')
            self.sounds.append('ding')
        self.step_time = 0.0
        self.step_flag_time = 0.0

    # -------------------------------------------------------------- main loop
    def update(self, dt, ctl):
        """ctl: inputs.Controls. Advances everything by dt seconds."""
        if self.finished or self.paused:
            return
        car = self.car
        self.time += dt
        self.lights.update(dt)

        # --- apply controls
        car.steer = ctl.steer
        car.throttle = ctl.throttle
        car.brake = ctl.brake
        # gear lever on the rig: act when it moves; if it went in without the
        # clutch (grind -> neutral), let it engage once the clutch is pressed
        if self.easy:
            self._easy_drive(dt)
        elif ctl.gear is not None:
            if ctl.gear != self._lever:
                self._lever = ctl.gear
                self.request_gear(ctl.gear)
            elif ctl.gear != car.gear and not self.auto_clutch and car.clutch_pedal > 0.75 and not self._shift:
                car.request_gear(ctl.gear)
        car.clutch_pedal = self._auto_clutch(dt) if self.auto_clutch else ctl.clutch
        if self.easy:
            car.handbrake = False
            self.seatbelt = True
        elif ctl.handbrake is not None:
            car.handbrake = ctl.handbrake
        if ctl.ignition and not self.easy:
            if not self.seatbelt and self.lesson.rule_enabled('no_seatbelt'):
                self.say('Seatbelt first! (press B)', 'hint')
            car.try_start_engine()
        self.horn = ctl.horn

        if self.indicator == 'left':
            self.ind_last_on['left'] = self.time
        elif self.indicator == 'right':
            self.ind_last_on['right'] = self.time

        # --- physics
        prev = (car.x, car.z, car.heading)
        grade = W.grade_at(car.x, car.z, car.heading)
        # a wheel over the kerb (wheels are 1.28 m fore/aft and 0.8 m out from the centre)
        off_road = not all(W.on_paved(px, pz) for px, pz in self.corners(half_len=1.3, half_w=0.85))
        if off_road:
            car.speed *= (1 - 0.6 * dt)
        car.step(dt, grade)
        # beginner mode hill-hold: with gas on in a forward gear the car won't roll back
        if self.auto_clutch and car.gear > 0 and car.speed < 0 and car.throttle > 0.02 and not car.handbrake:
            car.speed = 0.0
        car.y = W.height_at(car.x, car.z)
        car.pitch = math.degrees(math.atan(W.grade_at(car.x, car.z, car.heading)))
        self.max_kmh = max(self.max_kmh, abs(car.kmh))

        for ev in car.pop_events():
            if ev == 'stall':
                self.fault('stall', cooldown=1.0)
                self.sounds.append('stall')
            elif ev == 'grind':
                self.fault('grind', cooldown=1.0)
                self.sounds.append('grind')
            elif ev == 'start':
                self.sounds.append('start')
                self.say('Engine started', 'info')
            elif ev == 'lurch' and self.time - self._cool.get('lurch', -99) > 3:
                self._cool['lurch'] = self.time
                self.say('The car lurched! Clutch down or neutral before starting.', 'hint')

        # --- collisions
        if any(W.hits_building(px, pz) for px, pz in self.corners(half_len=2.1, half_w=0.9)):
            self.fault('crash_building', cooldown=3)
            self._bounce(prev)
        if self.in_lot() or W.in_rect(car.x, car.z, (W.LOT_RECT[0] - 3, W.LOT_RECT[1] - 3, W.LOT_RECT[2] + 3, W.LOT_RECT[3] + 3)):
            for b in self.lesson.parked_bays:
                r = W.bay_rect(b)
                r = (r[0] + 0.45, r[1] + 0.4, r[2] - 0.45, r[3] - 0.2)
                if any(W.in_rect(px, pz, r) for px, pz in self.corners()):
                    self.fault('parked_car', cooldown=3)
                    self._bounce(prev)
                    break
        if self.traffic:
            self.traffic.update(dt, self.lights, (car.x, car.z))
            hit = self.traffic.collides(car.x, car.z, car.heading)
            if hit:
                self.fault('crash_car', cooldown=4)
                self._bounce(prev)
                hit.speed = 0
        if off_road:
            self.fault('kerb', cooldown=5)

        self._rules(dt)
        self._junctions(dt)
        self._route_tracking()

        # --- lesson steps
        st = self.step
        if st:
            self.step_time += dt
            ok = st.check(self)
            if ok:
                self.step_flag_time += dt
            else:
                self.step_flag_time = 0.0
            if ok and self.step_flag_time >= st.hold:
                if st.done_text:
                    self.say(st.done_text, 'good')
                self.step_index += 1
                if self.step is None:
                    self.finish()
                else:
                    self._announce_step()
            elif st.hint and self.step_time > st.hint_after and not getattr(st, '_hinted', False):
                st._hinted = True
                self.say(st.hint, 'hint')

    # easy mode: engine always on, automatic gearbox, brake-at-standstill = reverse
    UP_KMH = (14, 28, 42, 58)       # shift up from gear 1,2,3,4 (light throttle)
    DOWN_KMH = (0, 9, 19, 31, 44)   # shift down from gear 2,3,4,5 -> index gear-1

    def _easy_drive(self, dt):
        car = self.car
        if not car.engine_on:
            car.try_start_engine()
        stopped = abs(car.speed) < 0.15
        if stopped and car.brake > config.EASY_REVERSE_BRAKE:
            self._brake_hold += dt
            if self._brake_hold > config.EASY_REVERSE_HOLD_S and not self._brake_latch:
                self._dir = -self._dir
                self._brake_latch = True
                self.say('REVERSE - release the brake, then press the gas' if self._dir < 0
                         else 'DRIVE - release the brake, then press the gas', 'info')
                self.sounds.append('tick')
        elif car.brake < 0.3 or not stopped:
            self._brake_hold = 0.0
            self._brake_latch = False
        if self._shift:
            return
        if self._dir < 0:
            g = -1
        else:
            g = car.gear if car.gear > 0 else 1
            kmh = abs(car.kmh)
            scale = 0.85 + 0.4 * car.throttle
            if g < 5 and kmh > self.UP_KMH[g - 1] * scale:
                g += 1
            elif g > 1 and kmh < self.DOWN_KMH[g - 1] * scale:
                g -= 1
        if g != car.gear:
            self.request_gear(g)

    def request_gear(self, g):
        """Gear change from the keyboard or the rig's lever."""
        if self.auto_clutch:
            if g != self.car.gear and not (self._shift and self._shift[0] == g):
                self._shift = [g, 0.0]
            return
        self.car.request_gear(g)

    def _auto_clutch(self, dt):
        """Automatic clutch for beginner mode. Returns the clutch pedal position."""
        car, sp = self.car, self.car.spec
        if self._shift:
            g, t = self._shift
            t += dt
            self._shift[1] = t
            car.clutch_pedal = 1.0
            if t > 0.15 and car.gear != g:
                car.request_gear(g)
            if t > 0.3:
                self._shift = None
            self._auto_e = 0.0
            return 1.0
        e = self._auto_e
        if car.gear == 0 or not car.engine_on or (car.brake > 0.03 and abs(car.speed) < 2.5) or car.rpm < 600:
            e = 0.0
        else:
            locked = abs(car.clutch_slip) < 3 and abs(car.speed) > 1.0
            want_rpm = 750 + 900 * car.throttle
            if locked or car.rpm > want_rpm + 100:
                e += (2.5 if locked else 0.9) * dt
            elif car.rpm < want_rpm - 150:
                e -= 1.5 * dt
        e = max(0.0, min(1.0, e))
        self._auto_e = e
        if e <= 0.0:
            return 1.0
        return sp.bite_start - e * (sp.bite_start - sp.bite_end)

    def _bounce(self, prev):
        car = self.car
        car.x, car.z = prev[0], prev[1]
        car.speed = -0.3 * car.speed
        if abs(car.speed) < 0.3:
            car.speed = 0.0

    # ------------------------------------------------------------- the rules
    def _rules(self, dt):
        car, kmh = self.car, abs(self.car.kmh)
        lim = self.lesson.speed_limit
        if self.timer('speed', kmh > lim + 3, dt) > 2.0:
            self.fault('speeding', cooldown=15)
        if self.in_lot() and self.timer('lotspeed', kmh > 12, dt) > 1.0:
            self.fault('lot_speed', cooldown=10)
        if self.timer('revspeed', car.speed < -8 / 3.6, dt) > 1.0:
            self.fault('reverse_speed', cooldown=10)
        if car.accel < -6.5 and car.speed > 1.0:
            self.fault('harsh_brake', cooldown=6)
        coasting = (car.gear == 0 or car.clutch_pedal > 0.7) and kmh > 12 and car.brake < 0.1
        if self.timer('coast', coasting, dt) > 3.0:
            self.fault('coasting', cooldown=10)
        if self.timer('rev', car.rpm > 5000, dt) > 1.5:
            self.fault('over_rev', cooldown=10)
        lab = (car.engine_on and car.gear > 1 and car.clutch_engagement > 0.9
               and car.rpm < 1050 and car.throttle > 0.3)
        if self.timer('labour', lab, dt) > 1.5:
            self.fault('labouring', cooldown=10)
        if self.timer('hb', car.handbrake and kmh > 3, dt) > 1.5:
            self.fault('handbrake_drive', cooldown=10)
        if self.timer('belt', not self.seatbelt and kmh > 3, dt) > 1.0:
            self.fault('no_seatbelt', cooldown=60)
        # rolling back (not in reverse)
        if car.gear != -1 and car.speed < 0:
            self._rollback_dist += -car.speed * dt
            if self._rollback_dist > 0.6:
                self.fault('rollback', cooldown=8)
                self._rollback_dist = -99
        elif car.speed > 0.2 or car.gear == -1:
            self._rollback_dist = 0.0

        # lane discipline (only on two-way road segments, not in junctions)
        own = None
        if W.junction_at(car.x, car.z, margin=2.0) is None and not self.in_lot():
            off, seg = W.lane_offset(car.x, car.z, car.heading)
            near_dead_end = seg and any(n in W.DEAD_ENDS and math.dist(W.NODES[n], (car.x, car.z)) < 25 for n in seg)
            if off is not None and not near_dead_end and car.speed > 0.5:
                own = off * W.correct_side_sign()   # 0 = centre line, 4.5 = kerb
                self.lane_err_sum += abs(own - W.LANE_OFFSET)
                self.lane_err_n += 1
        self.lane_own = own
        if self.timer('wrongside', own is not None and own < -1.0, dt) > 1.2:
            self.fault('wrong_side', cooldown=12)
        if self.timer('drift', own is not None and own < 0.6, dt) > 1.0 and car.speed > 1.0:
            self.fault('lane_drift', cooldown=8)
        # indicator left on long after a turn
        if self._last_turn_exit and self.indicator:
            t, d = self._last_turn_exit
            if self.time - t > 10 and car.distance - d > 80:
                self.fault('signal_left_on', cooldown=20)
                self._last_turn_exit = None

    def _junctions(self, dt):
        car = self.car
        j = W.junction_at(car.x, car.z, margin=W.KERB_R)
        # stopped correctly at a red light?
        seg = W.segment_at(car.x, car.z)
        if seg and abs(car.speed) < 0.3:
            off, _ = W.lane_offset(car.x, car.z, car.heading)
            for n in seg:
                if n in W.SIGNALS:
                    d = math.dist(W.NODES[n], (car.x, car.z))
                    hx, hz = W.heading_vec(car.heading)
                    towards = (W.NODES[n][0] - car.x) * hx + (W.NODES[n][1] - car.z) * hz > 0
                    st = self.lights.state(n, W.axis_of(car.heading))
                    key = (n, int(self.time // W.TrafficLights.CYCLE))
                    if towards and d < 30 and st == 'red' and key not in self._red_stopped_at:
                        self._red_stopped_at.add(key)
                        self.red_stops += 1
                        self.say('Good, stopped for the red light', 'good')

        # remember the light colour at the moment the car crosses a stop line
        if seg and car.speed > 0:
            hx, hz = W.heading_vec(car.heading)
            for n in seg:
                if n in W.SIGNALS:
                    d = (W.NODES[n][0] - car.x) * hx + (W.NODES[n][1] - car.z) * hz - 2.0   # front bumper
                    prev = self._stopline_d.get(n)
                    self._stopline_d[n] = d
                    if prev is not None and prev > W.STOP_BACK >= d:
                        self._crossed = [n, self.lights.state(n, W.axis_of(car.heading)), self.time, abs(car.speed)]
        if self._crossed:
            self._crossed[3] = min(self._crossed[3], abs(car.speed))

        if j is None:
            self._seg_heading = car.heading
        if j != self._junction:
            if j is not None:          # entering
                st = self.lights.state(j, W.axis_of(car.heading))
                cr = self._crossed
                if cr and cr[0] == j and self.time - cr[2] < 60:
                    if cr[3] < 0.3 and cr[1] == 'red':
                        self.fault('stop_line', cooldown=5)   # stopped over the line, then went on green
                    else:
                        st = cr[1]      # judged when crossing the line
                    self._crossed = None
                if st == 'red' and car.speed > 0.5:
                    self.fault('red_light', cooldown=5)
                    self.sounds.append('horn_other')
                snapped = (round(getattr(self, '_seg_heading', car.heading) / 90.0) * 90) % 360
                self._jentry = (j, snapped, self.time, abs(car.kmh))
            elif self._jentry:         # leaving
                jn, h0, t0, v = self._jentry
                h1 = (round(car.heading / 90.0) * 90) % 360
                d = (h1 - h0 + 540) % 360 - 180
                if abs(d) > 45 and abs(d) < 135 and W.node_degree(jn) >= 3:
                    need = 'right' if d > 0 else 'left'
                    other = 'left' if need == 'right' else 'right'
                    if self.ind_last_on[need] < t0 - 5.0:
                        if self.ind_last_on[other] >= t0 - 5.0:
                            self.fault('wrong_signal', cooldown=3)
                        else:
                            self.fault('no_signal', cooldown=3)
                    self._last_turn_exit = (self.time, car.distance)
                self._jentry = None
            self._junction = j
        if j and self._jentry:
            jn, h0, t0, v = self._jentry
            self._jentry = (jn, h0, t0, max(v, abs(car.kmh)))
            d = (car.heading - h0 + 540) % 360 - 180
            if abs(d) > 30 and abs(car.kmh) > 24:
                self.fault('turn_speed', cooldown=8)

    # ---------------------------------------------------------------- routing
    def _route_tracking(self):
        """Follow the lesson route; re-route after a wrong turn."""
        if not self.route:
            return
        car = self.car
        if W.junction_at(car.x, car.z, margin=1.0):
            return
        off, seg = W.lane_offset(car.x, car.z, car.heading)
        if not seg:
            return
        a, b = seg
        if W.heading_between(a, b) is not None:
            hx, hz = W.heading_vec(car.heading)
            (ax, az), (bx, bz) = W.NODES[a], W.NODES[b]
            if (bx - ax) * hx + (bz - az) * hz < 0:
                a, b = b, a
        R, k = self.route, self.route_k
        if (a, b) == (R[k - 1], R[k]):
            return
        if k + 1 < len(R) and (a, b) == (R[k], R[k + 1]):
            self.route_k += 1
            return
        if k + 1 >= len(R):     # on/after the last leg: anything goes
            return
        # somewhere else: wrong turn or U-turn -> re-route
        path = W.shortest_path(b, R[-1], banned_first=a)
        if path is None:
            path = W.shortest_path(b, R[-1])
        if not path:
            return
        if a == R[k]:            # left the junction the wrong way
            self.fault('off_route', cooldown=5)
        self.route = [a] + path
        if len(self.route) < 2:
            self.route = [a, b]
        self.route_k = 1
        self.say('Re-routing... follow the new directions', 'hint')

    def route_target(self):
        """(node, turn kind, distance m) of the next instruction, or None."""
        if not self.route:
            return None
        R, k = self.route, self.route_k
        node = R[k]
        dist = math.dist(W.NODES[node], (self.car.x, self.car.z))
        if k + 1 < len(R):
            return node, W.turn_kind(R[k - 1], node, R[k + 1]), dist
        return node, 'end', dist

    def on_final_leg(self, past=30.0):
        if not self.route:
            return True
        R, k = self.route, self.route_k
        if k + 1 < len(R):
            return False
        return math.dist(W.NODES[R[k - 1]], (self.car.x, self.car.z)) > past and \
            W.junction_at(self.car.x, self.car.z, 2) is None

    # ------------------------------------------------------------------ end
    def finish(self, aborted=False):
        if self.finished:
            return
        self.finished = True
        c = self.counts()
        passed = (not aborted and c['serious'] == 0 and c['dangerous'] == 0
                  and c['minor'] <= self.lesson.max_minors)
        lane = (self.lane_err_sum / self.lane_err_n) if self.lane_err_n else None
        self.result = {
            'passed': passed, 'aborted': aborted, 'score': self.score(), 'counts': c,
            'time': self.time, 'faults': list(self.faults), 'lane_error': lane,
            'red_stops': self.red_stops, 'max_kmh': self.max_kmh,
            'extra': self.lesson.extra_feedback(self),
        }
        self.sounds.append('finish')
