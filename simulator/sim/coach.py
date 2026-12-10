"""
The on-screen driving coach: looks at what the car is doing and tells the
learner the ONE next thing to do, with which pedal / gear to use.

cue(session, rig) -> dict or None
    text    big instruction, e.g. 'CHANGE UP TO 2nd'
    pedal   'clutch' | 'brake' | 'throttle' | None   (pedal to glow)
    action  'PUSH' | 'LIFT' | 'HOLD' | 'EASE'           (label over that pedal)
    gear    target gear to glow on the H diagram, or None
    urgent  True = red, for safety
"""
import math

from . import config
from . import world as W

GEAR_WORD = {-1: 'REVERSE', 0: 'NEUTRAL', 1: '1st', 2: '2nd', 3: '3rd', 4: '4th', 5: '5th'}


def keys(rig):
    if rig:
        return {'ign': 'ignition button', 'hb': 'handbrake lever', 'left': 'left indicator',
                'right': 'right indicator', 'belt': 'seatbelt switch', 'gear': 'gear lever'}
    return {'ign': 'I', 'hb': 'SPACE', 'left': 'Z', 'right': 'X', 'belt': 'B', 'gear': 'keys 1-5 / R / N'}


def _c(text, pedal=None, action=None, gear=None, urgent=False):
    return {'text': text, 'pedal': pedal, 'action': action, 'gear': gear, 'urgent': urgent}


def _light_ahead(s):
    """(distance to stop line, state) for a signal the car is driving towards, or None."""
    car = s.car
    seg = W.segment_at(car.x, car.z)
    if not seg or car.speed < 0.3:
        return None
    hx, hz = W.heading_vec(car.heading)
    for n in seg:
        if n not in W.SIGNALS:
            continue
        nx, nz = W.NODES[n]
        along = (nx - car.x) * hx + (nz - car.z) * hz
        if along <= 0:
            continue
        to_line = along - W.STOP_BACK - 2.0          # front bumper to stop line
        st = s.lights.state(n, W.axis_of(car.heading))
        if -0.5 < to_line < 55:
            return to_line, st
    return None


def stopping_easy(s):
    return bool(s.route) and s.on_final_leg(30)


def cue(s, rig=False):
    if s.finished or s.paused:
        return None
    car = s.car
    k = keys(rig)
    manual = not s.auto_clutch
    kmh = abs(car.kmh)
    step = s.step
    clutch_word = 'PUSH THE CLUTCH DOWN, ' if manual else ''

    # ---------------------------------------------------- 1. safety first
    la = _light_ahead(s)
    if la:
        d, st = la
        if st == 'red' or (st == 'amber' and d > 12):
            if kmh > 1:
                return _c(f'{st.upper()} LIGHT - STOP BEFORE THE WHITE LINE ({max(0, d):.0f} m)', 'brake', 'PUSH', urgent=True)
            return _c('WAIT FOR GREEN', 'brake', 'HOLD')
    if kmh > s.lesson.speed_limit + 1:
        return _c(f'TOO FAST - SLOW DOWN TO {s.lesson.speed_limit} km/h', 'brake', 'EASE', urgent=True)
    rt = s.route_target()
    if rt and rt[1] in ('left', 'right') and rt[2] < 45 and kmh > 22:
        return _c(f'SLOW DOWN FOR THE {rt[1].upper()} TURN', 'brake', 'PUSH', gear=2, urgent=True)

    # ---------------------------------------------- 2. lesson's own cue
    if step is not None and step.cue is not None:
        c = step.cue(s) if callable(step.cue) else step.cue
        if c:
            return c

    # ------------------------------------------------------ 3. basics
    if s.easy:
        if getattr(s, '_dir', 1) < 0 and kmh < 1:
            return _c('REVERSE: press the gas gently', 'throttle', 'EASE')
        if stopping_easy(s):
            return _c('PULL OVER AND STOP' if kmh > 1 else 'STOPPED - WELL DONE')
        if rt and rt[1] in ('left', 'right') and rt[2] < 75 and s.indicator != rt[1]:
            return _c(f'SIGNAL {rt[1].upper()} NOW ({k[rt[1]]})')
        if s.indicator and s._last_turn_exit and s.time - s._last_turn_exit[0] > 3 and not (rt and rt[2] < 75):
            return _c(f'CANCEL THE INDICATOR ({k[s.indicator]})')
        return None
    if not s.seatbelt:
        return _c(f'FASTEN YOUR SEATBELT ({k["belt"]})')
    if not car.engine_on:
        if manual and car.gear != 0 and car.clutch_pedal < 0.8:
            return _c(f'CLUTCH DOWN, THEN START THE ENGINE ({k["ign"]})', 'clutch', 'PUSH')
        return _c(f'START THE ENGINE ({k["ign"]})', 'clutch' if manual else None, 'PUSH' if manual else None)

    stopping = bool(s.route) and s.on_final_leg(30)
    if stopping:
        if kmh > 1:
            side = 'LEFT' if config.DRIVE_ON_LEFT else 'RIGHT'
            if manual and kmh < 10 and car.clutch_pedal < 0.7:
                return _c('PUSH THE CLUTCH DOWN BEFORE YOU STOP', 'clutch', 'PUSH')
            return _c(f'PULL OVER TO THE {side} AND STOP', 'brake', 'EASE')
        if not car.handbrake:
            return _c(f'HANDBRAKE ON ({k["hb"]})', 'brake', 'HOLD')
        if car.gear != 0:
            return _c(f'SELECT NEUTRAL ({"N" if not rig else k["gear"]})', 'clutch' if manual else None, 'PUSH' if manual else None, gear=0)

    if kmh < 1 and car.gear == 0 and not stopping:
        return _c(f'{clutch_word}SELECT 1st GEAR', 'clutch' if manual else None, 'PUSH' if manual else None, gear=1)
    if car.handbrake and car.gear != 0 and kmh < 1 and (car.throttle > 0.05 or car.clutch_engagement > 0.05 or not manual):
        return _c(f'RELEASE THE HANDBRAKE ({k["hb"]})')

    # moving off with the clutch
    if manual and car.gear in (1, -1) and kmh < 6 and not car.handbrake and car.brake < 0.1:
        e = car.clutch_engagement
        if e < 0.05:
            return _c('LIFT THE CLUTCH SLOWLY TO THE BITING POINT', 'clutch', 'LIFT')
        if e < 0.6:
            return _c('HOLD THE CLUTCH HERE, ADD A LITTLE GAS', 'throttle', 'EASE')

    # signalling for the next turn
    if rt and rt[1] in ('left', 'right') and rt[2] < 75 and s.indicator != rt[1]:
        return _c(f'SIGNAL {rt[1].upper()} NOW ({k[rt[1]]})')
    if s.indicator and s._last_turn_exit and s.time - s._last_turn_exit[0] > 3 and not (rt and rt[2] < 75):
        return _c(f'CANCEL THE INDICATOR ({k[s.indicator]})')

    # stopping in gear
    if manual and car.gear > 0 and kmh < 9 and car.brake > 0.1 and car.clutch_pedal < 0.7:
        return _c('PUSH THE CLUTCH DOWN BEFORE THE CAR STOPS', 'clutch', 'PUSH', urgent=True)

    # gear changes
    if car.gear >= 1 and car.clutch_engagement > 0.9 and car.speed > 0:
        if car.gear < 5 and car.rpm > 2800 and car.throttle > 0.05:
            g = car.gear + 1
            return _c(f'{clutch_word}CHANGE UP TO {GEAR_WORD[g]}', 'clutch' if manual else 'throttle',
                      'PUSH' if manual else 'EASE', gear=g)
        if car.gear > 1 and car.rpm < 1150:
            g = car.gear - 1
            return _c(f'{clutch_word}CHANGE DOWN TO {GEAR_WORD[g]}', 'clutch' if manual else None,
                      'PUSH' if manual else None, gear=g)
    if car.handbrake and kmh > 2:
        return _c(f'RELEASE THE HANDBRAKE ({k["hb"]})', urgent=True)
    return None
