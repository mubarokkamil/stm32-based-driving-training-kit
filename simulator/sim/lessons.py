"""
Training lessons. Each lesson is a list of steps; a step is an instruction
for the learner plus a check that tells when it has been done.

To add your own lesson copy one of the make_* functions and add it to
LESSONS at the bottom.
"""
import math

from .coach import _c

from . import config
from . import world as W

KEEP = 'left' if config.DRIVE_ON_LEFT else 'right'
AWAY = 'right' if config.DRIVE_ON_LEFT else 'left'   # signal to pull out
GEAR_NAMES = {-1: 'R', 0: 'N', 1: '1', 2: '2', 3: '3', 4: '4', 5: '5'}


class Step:
    def __init__(self, text, check, hint=None, hint_after=12.0, hold=0.0, done_text=None, cue=None):
        self.cue = cue      # big on-screen coach prompt for this step (dict or fn(session))
        self.text, self.check, self.hint = text, check, hint
        self.hint_after, self.hold, self.done_text = hint_after, hold, done_text


class Lesson:
    def __init__(self, key, title, summary, spawn, steps, traffic=0, route=None,
                 rules=None, disabled_rules=(), max_minors=15, speed_limit=None,
                 parked_bays=(), target_bay=None, manual_only=False):
        self.key, self.title, self.summary = key, title, summary
        self.spawn, self.steps, self.traffic, self.route = spawn, steps, traffic, route
        self.rules, self.disabled = rules, set(disabled_rules)
        self.max_minors = max_minors
        self.speed_limit = speed_limit or config.TOWN_SPEED_LIMIT_KMH
        self.parked_bays = list(parked_bays)
        self.target_bay = target_bay
        self.manual_only = manual_only     # clutch lessons ignore beginner mode
        for st in steps:
            if st.check is secured and st.cue is None:
                st.cue = secure_cue

    def rule_enabled(self, key):
        if key in self.disabled:
            return False
        return self.rules is None or key in self.rules

    def on_start(self, session):
        pass

    def extra_feedback(self, s):
        lines = []
        if s.lane_err_n > 50:
            e = s.lane_err_sum / s.lane_err_n
            grade = 'excellent' if e < 0.5 else 'good' if e < 0.9 else 'needs practice'
            lines.append(f'Lane keeping: average {e:.2f} m from the lane centre ({grade}).')
        if s.red_stops:
            lines.append(f'You stopped correctly at {s.red_stops} red light(s).')
        if self.target_bay is not None:
            lines += parking_feedback(s, self.target_bay)
        return lines


# --------------------------------------------------------------- helpers
def spawn_on(a, b, dist, engine_on=True, seatbelt=True, gear=0, handbrake=True):
    """Spawn parked by the kerb on segment a->b, `dist` metres from a."""
    x, z = W.lane_point(a, b, dist)
    # move a little towards the kerb
    h = W.heading_between(a, b)
    hx, hz = W.heading_vec(h)
    rx, rz = hz, -hx
    k = 0.9 * W.correct_side_sign()
    return dict(x=x + rx * k, z=z + rz * k, heading=h, engine_on=engine_on,
                seatbelt=seatbelt, gear=gear, handbrake=handbrake)


def kmh(s):
    return abs(s.car.kmh)


def stopped(s):
    return abs(s.car.speed) < 0.05


def secured(s):
    return stopped(s) and (s.easy or (s.car.handbrake and s.car.gear == 0))


def secure_cue(s):
    if s.easy:
        return _c('STOP THE CAR', 'brake', 'PUSH') if not stopped(s) else None
    if not stopped(s):
        return _c('STOP THE CAR', 'brake', 'PUSH')
    if not s.car.handbrake:
        return _c('HANDBRAKE ON (SPACE)')
    return _c('SELECT NEUTRAL (N)', gear=0)


def moving_off_steps():
    """Standard move-off routine used at the start of most lessons."""
    return [
        Step(lambda s: 'Easy mode: the car is already in gear. Get ready to move off' if s.easy
             else 'Prepare to move off: select 1st gear (press 1)' if s.auto_clutch
             else 'Prepare to move off: clutch DOWN and select 1st gear',
             lambda s: s.car.gear == 1 and s.car.engine_on,
             hint='Hold Left Shift (clutch), then press 1. If the engine is off, press I to start it.'),
        Step(lambda s: f'Signal {AWAY} (press {"X" if AWAY == "right" else "Z"}) and gently press the gas'
             if s.easy else
             f'Signal {AWAY} (press {"X" if AWAY == "right" else "Z"}), release the handbrake (Space) and gently press the gas'
             if s.auto_clutch else
             f'Signal {AWAY} (press {"X" if AWAY == "right" else "Z"}), find the biting point, release the handbrake (Space) and move off',
             lambda s: kmh(s) > 6,
             hint='Let the clutch come up slowly (or hold E) until the rpm dips, add a little gas, then release the handbrake.'),
    ]


def route_text(s):
    t = s.route_target()
    if t is None:
        return 'Follow the road'
    node, kind, dist = t
    d = int(round(dist / 10.0)) * 10
    if kind == 'end':
        return f'After the junction, pull up on the {KEEP} when safe and stop'
    if kind == 'straight':
        return f'At the next junction ({d} m), go straight ahead'
    if kind == 'u-turn':
        return 'Turn around safely when you can'
    return f'At the next junction ({d} m), turn {kind.upper()}' + ('' if node not in W.SIGNALS else '  -  watch the traffic lights')


def route_steps():
    return [
        Step(route_text, lambda s: s.on_final_leg() and secured(s),
             hint='Follow the arrow above the road and the minimap (top right).', hint_after=60),
    ]


def parking_feedback(s, bay):
    x0, z0, x1, z1 = W.bay_rect(bay)
    cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
    c = s.car
    side = abs(c.x - cx)
    h = c.heading % 360
    ang = min(h, 360 - h)
    inside = all(W.in_rect(px, pz, (x0 - 0.05, z0 - 0.1, x1 + 0.05, z1 + 0.3)) for px, pz in s.corners())
    return [
        f'Parked inside the bay lines: {"YES" if inside else "NO"}',
        f'Distance from bay centre line: {side:.2f} m ({"great" if side < 0.25 else "ok" if side < 0.5 else "off-centre"})',
        f'Angle to the bay: {ang:.0f} deg ({"straight" if ang < 4 else "ok" if ang < 9 else "crooked"})',
    ]


def in_bay(s, bay, max_angle=12):
    x0, z0, x1, z1 = W.bay_rect(bay)
    ok = all(W.in_rect(px, pz, (x0 - 0.05, z0 - 0.1, x1 + 0.05, z1 + 0.3)) for px, pz in s.corners())
    h = s.car.heading % 360
    ang = min(h, 360 - h)                 # facing north = reversed in
    return ok and ang < max_angle


# --------------------------------------------------------------- lessons
def make_cockpit():
    return Lesson(
        'basics', '1. Cockpit drill & moving off',
        'Seatbelt, starting the engine, the biting point and your first metres. '
        'Then stop smoothly and secure the car.',
        spawn_on('C1', 'LOT', 40, engine_on=False, seatbelt=False),
        [
            Step('Welcome! First, fasten your seatbelt (press B)', lambda s: s.seatbelt, done_text='Click! Seatbelt on.'),
            Step('Push the CLUTCH all the way down and keep it there (hold Left Shift)',
                 lambda s: s.car.clutch_pedal > 0.9, hold=0.3, cue=_c('PUSH THE CLUTCH ALL THE WAY DOWN', 'clutch', 'PUSH'),
                 hint='Keyboard: hold Left Shift or Q. Rig: push the left pedal to the floor.'),
            Step('Check the gear lever is in NEUTRAL (N), then start the engine (press I)',
                 lambda s: s.car.engine_on, hint='Gear N shows on the dashboard. Press N to select neutral.'),
            Step('Clutch still down: select 1st gear (press 1)', lambda s: s.car.gear == 1,
                 cue=_c('KEEP THE CLUTCH DOWN, SELECT 1st GEAR', 'clutch', 'HOLD', gear=1)),
            Step(f'Check your mirror and blind spot, then signal {AWAY} to pull out (press {"X" if AWAY == "right" else "Z"})',
                 lambda s: s.indicator == AWAY, cue=_c(f'SIGNAL {AWAY.upper()} ({"X" if AWAY == "right" else "Z"})')),
            Step('Now lift the clutch SLOWLY until the rpm dips a little: this is the BITING POINT. Hold it there.',
                 lambda s: 0.08 < s.car.clutch_engagement < 0.7 and s.car.engine_on, hold=0.6,
                 hint='Keyboard: hold E to rest the clutch at the biting point. Rig: lift the pedal about halfway.',
                 hint_after=8, done_text='That is the biting point. Remember where it is!',
                 cue=lambda s: _c('LIFT THE CLUTCH SLOWLY... STOP AT THE BITING POINT', 'clutch', 'LIFT')
                 if s.car.clutch_engagement < 0.08 else _c('HOLD IT THERE!', 'clutch', 'HOLD')),
            Step('Keep the clutch at the biting point and release the HANDBRAKE (Space)',
                 lambda s: not s.car.handbrake, cue=_c('HOLD THE CLUTCH STILL, RELEASE THE HANDBRAKE (SPACE)', 'clutch', 'HOLD')),
            Step('Add a little gas and slowly lift the clutch the rest of the way. Move off!',
                 lambda s: kmh(s) > 6 and s.car.clutch_pedal < 0.2,
                 hint='If you stall: clutch down, neutral, restart (I), and try again more slowly.',
                 cue=lambda s: _c('A LITTLE GAS, THEN LIFT THE CLUTCH SLOWLY', 'throttle', 'EASE')
                 if s.car.throttle < 0.08 else _c('KEEP LIFTING THE CLUTCH SLOWLY', 'clutch', 'LIFT')),
            Step('Cancel the indicator', lambda s: s.indicator is None,
                 cue=_c(f'CANCEL THE INDICATOR (press {"X" if AWAY == "right" else "Z"} again)')),
            Step(f'Keep {KEEP.upper()} in your lane and gently accelerate to 15-20 km/h', lambda s: kmh(s) > 14),
            Step('Now stop: ease off the gas, brake gently, push the clutch down just before you stop',
                 lambda s: stopped(s) and s.car.engine_on, hold=0.5,
                 hint='Clutch down before the car starts to shake, or it will stall.'),
            Step('Secure the car: handbrake ON (Space) and select NEUTRAL (N)', secured,
                 done_text='Well done! That is the basic move-off and stop routine.'),
        ],
        disabled_rules={'coasting', 'speeding', 'no_seatbelt'}, max_minors=6, manual_only=True)


def make_gears():
    return Lesson(
        'gears', '2. Changing gears',
        'Change up through the gears as you speed up and back down as you slow, '
        'on a long, quiet straight road.',
        spawn_on('C1', 'LOT', 40),
        moving_off_steps() + [
            Step('At about 15 km/h change up to 2nd: clutch down, lift off the gas, select 2, clutch up smoothly',
                 lambda s: s.car.gear == 2 and s.car.clutch_pedal < 0.15 and kmh(s) > 8,
                 hint='The rpm should be around 2500 when you change up.'),
            Step('Accelerate to about 25 km/h and change up to 3rd', lambda s: s.car.gear == 3 and s.car.clutch_pedal < 0.15 and kmh(s) > 18),
            Step('Accelerate to 35-40 km/h and change up to 4th', lambda s: s.car.gear == 4 and s.car.clutch_pedal < 0.15 and kmh(s) > 30,
                 hint='Do not go over 40 km/h: this is a town road.'),
            Step('Brake gently down to about 25 km/h, then change DOWN to 3rd', lambda s: s.car.gear == 3 and s.car.clutch_pedal < 0.15 and kmh(s) < 32),
            Step('Slow to under 20 km/h and change down to 2nd', lambda s: s.car.gear == 2 and s.car.clutch_pedal < 0.15 and kmh(s) < 22),
            Step(f'Pull up on the {KEEP} and stop smoothly (clutch down just before stopping)', lambda s: stopped(s) and s.car.engine_on, hold=0.5),
            Step('Secure the car: handbrake on, neutral', secured, done_text='Great gear work!'),
        ],
        disabled_rules={'coasting'}, max_minors=8, manual_only=True)


def make_lane():
    return Lesson(
        'lane', '3. Steering & lane keeping',
        'Drive one lap around a town block. Stay in the middle of your lane, '
        'slow down for the corners and signal every turn.',
        spawn_on('A1', 'B1', 25),
        moving_off_steps() + route_steps(),
        traffic=3, route=['A1', 'B1', 'B2', 'A2', 'A1', 'B1'])


def make_junctions():
    return Lesson(
        'junctions', '4. Turning at junctions',
        'Left and right turns: Mirror - Signal - Manoeuvre. Slow down to 10-20 km/h '
        'in 2nd gear for each turn and cancel the signal afterwards.',
        spawn_on('A1', 'A2', 25),
        moving_off_steps() + route_steps(),
        traffic=6, route=['A1', 'A2', 'B2', 'B3', 'C3', 'C2', 'B2', 'B1', 'C1'])


def make_lights():
    return Lesson(
        'lights', '5. Traffic lights',
        'Approach signal junctions ready to stop. Stop behind the white line on red '
        'and amber, go when green and the junction is clear.',
        spawn_on('B1', 'B2', 30),
        moving_off_steps() + route_steps(),
        traffic=8, route=['B1', 'B2', 'B3', 'C3', 'C2', 'B2', 'A2', 'A1'])


def make_hill():
    x, z = W.lane_point('A3', 'HILL_END', 85)      # part way up the slope
    sp = dict(x=x, z=z, heading=0.0, engine_on=True, gear=0, handbrake=True, seatbelt=True)
    return Lesson(
        'hill', '6. Hill start',
        'Move off uphill without rolling back, using the handbrake, gas and the '
        'biting point together. Then drive down the other side under control.',
        sp,
        [
            Step('You are stopped on a steep hill. Clutch down and select 1st gear', lambda s: s.car.gear == 1),
            Step('Press the gas to hold about 1500-2000 rpm', lambda s: s.car.rpm > 1400, hold=0.4,
                 cue=_c('PRESS THE GAS: HOLD 1500-2000 rpm', 'throttle', 'PUSH'),
                 hint='More gas than on the flat: the car must pull itself uphill.'),
            Step(lambda s: 'Keep the gas steady (the automatic clutch will bite)' if s.auto_clutch else
                 'Keep the gas steady and lift the clutch to the biting point (rpm dips, car strains)',
                 lambda s: (s.car.clutch_engagement > 0.12 or s.auto_clutch) and s.car.engine_on, hold=0.5,
                 hint='Keyboard: hold E (biting point) with W held lightly.',
                 cue=lambda s: None if s.auto_clutch else _c('KEEP THE GAS, LIFT THE CLUTCH TO THE BITING POINT', 'clutch', 'LIFT')),
            Step('Release the handbrake (Space). Do not let the car roll back!', lambda s: not s.car.handbrake,
                 cue=_c('RELEASE THE HANDBRAKE - KEEP THE GAS ON', 'throttle', 'HOLD')),
            Step(lambda s: 'Drive to the top of the hill' if s.auto_clutch else 'Lift the clutch fully and drive to the top of the hill', lambda s: s.car.z > W.NODES['A3'][1] + 150),
            Step('Drive down the hill in 2nd gear, controlling speed with gentle braking',
                 lambda s: s.car.z > W.NODES['A3'][1] + 255 and s.car.gear in (1, 2)),
            Step('Stop at the end of the road and secure the car', lambda s: secured(s) and s.car.z > W.NODES['A3'][1] + 255,
                 done_text='Hill start mastered!'),
        ],
        disabled_rules={'coasting', 'lane_drift'}, max_minors=6)


def make_parking():
    bay = W.TARGET_BAY
    x0, z0, x1, z1 = W.bay_rect(bay)
    return Lesson(
        'parking', '7. Reverse bay parking',
        'In the car park, reverse into the green bay between the parked cars. '
        'Slow is smooth: use clutch control, not the gas.',
        dict(x=W.LOT_RECT[0] + 8, z=z1 + 6.0, heading=90.0, engine_on=True, gear=0,
             handbrake=True, seatbelt=True),
        [
            Step('Select 1st, release the handbrake and creep forward along the row of bays',
                 lambda s: kmh(s) > 3),
            Step('Drive past the GREEN bay (on your right) and stop when the middle of your car is about one bay past it',
                 lambda s: stopped(s) and x1 + 0.8 < s.car.x < x1 + 7,
                 hint='Stop with the green bay just behind your rear doors.'),
            Step('Clutch down and select REVERSE (press R)', lambda s: s.car.gear == -1,
                 cue=lambda s: _c('SELECT REVERSE (R)', None if s.auto_clutch else 'clutch', None if s.auto_clutch else 'PUSH', gear=-1)),
            Step('Reverse slowly. Steer RIGHT (full lock) to swing the back of the car into the bay',
                 lambda s: s.car.z < z1 + 1.0,
                 cue=_c('REVERSE SLOWLY AND STEER RIGHT', 'brake', 'EASE'),
                 hint='Use the chase camera (V) or rear view. Straighten up when the car is parallel to the lines.'),
            Step('Straighten the wheel and reverse until the car is fully inside the bay, then stop',
                 lambda s: stopped(s) and in_bay(s, bay), hold=0.5,
                 cue=_c('STRAIGHTEN THE WHEEL, KEEP REVERSING SLOWLY', 'brake', 'EASE'),
                 hint='Not lined up? Drive forward a little (1st gear) and try again.', hint_after=25),
            Step('Secure the car: handbrake on, neutral', secured, done_text='Parked!'),
        ],
        rules=None, disabled_rules={'coasting', 'lane_drift', 'wrong_side'},
        speed_limit=15, parked_bays=W.PARKED_BAYS, target_bay=bay, max_minors=6)


def make_test():
    return Lesson(
        'test', '8. Mock driving test',
        'A full test route with traffic and traffic lights. Start from scratch '
        '(seatbelt, engine). Pass with no serious/dangerous faults and at most 15 minors.',
        spawn_on('LOT', 'C1', 480, engine_on=False, seatbelt=False),
        [
            Step(lambda s: 'Easy mode: seatbelt and engine are already sorted. Carry on' if s.easy else 'Cockpit drill: seatbelt (B), clutch down, neutral, start the engine (I)',
                 lambda s: s.seatbelt and s.car.engine_on),
        ] + moving_off_steps() + route_steps(),
        traffic=10, route=['LOT', 'C1', 'B1', 'B2', 'B3', 'A3', 'A2', 'B2', 'C2', 'C3'])


def make_free():
    return Lesson(
        'free', '9. Free drive',
        'Drive anywhere in town with traffic. All rules are checked. Press Esc to end '
        'and see your report.',
        spawn_on('A1', 'B1', 25),
        [Step('Free drive: explore the town. Press Esc to finish and get your report.', lambda s: False)],
        traffic=12)


LESSONS = [make_cockpit, make_gears, make_lane, make_junctions, make_lights,
           make_hill, make_parking, make_test, make_free]
