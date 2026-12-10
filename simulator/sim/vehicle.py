"""
Vehicle physics for a small manual-transmission hatchback.

Pure Python, no graphics, so it can be tested on its own:
    python -m sim.vehicle

Model summary
-------------
* Engine: torque curve x throttle, internal friction, idle controller
  (like a real car's ECU keeps ~800 rpm), stalls below ~450 rpm.
* Clutch: pedal travel -> engagement with a configurable biting point.
  Clutch torque is a friction model limited by clamp capacity, so you
  can slip it, ride it, and stall the car if you dump it.
* Gearbox: 5 forward + reverse. Selecting a gear while the clutch is not
  pressed grinds and is refused.
* Body: longitudinal dynamics (drive force, rolling resistance, aero drag,
  brakes, handbrake, gravity on slopes) and a kinematic bicycle model for
  steering.
"""
import math
from dataclasses import dataclass, field

G = 9.81


@dataclass
class CarSpec:
    mass: float = 1150.0            # kg
    wheelbase: float = 2.55         # m
    wheel_radius: float = 0.30      # m
    max_steer_deg: float = 35.0     # road-wheel angle at full lock
    gear_ratios: dict = field(default_factory=lambda: {
        -1: -3.55, 0: 0.0, 1: 3.55, 2: 2.05, 3: 1.38, 4: 1.03, 5: 0.82})
    final_drive: float = 4.06
    driveline_eff: float = 0.90
    engine_inertia: float = 0.16    # kg m^2 (engine + flywheel)
    idle_rpm: float = 800.0
    stall_rpm: float = 400.0
    redline_rpm: float = 6500.0
    clutch_capacity: float = 210.0  # Nm when fully engaged
    clutch_stiffness: float = 25.0  # Nm per rad/s of slip
    bite_start: float = 0.62        # clutch pedal position (1=floored) where it starts to bite
    bite_end: float = 0.22          # pedal position where it is fully engaged
    max_brake_force: float = 11000.0  # N, all four wheels
    handbrake_force: float = 3500.0
    rolling_coeff: float = 0.013
    drag_coeff: float = 0.42        # 0.5 * rho * Cd * A


def torque_curve(rpm):
    """Peak engine torque (Nm) at full throttle for a 1.3 l petrol engine."""
    pts = [(0, 0), (600, 70), (1000, 95), (2000, 112), (3000, 122),
           (4000, 126), (5000, 118), (6000, 102), (6800, 80), (7500, 0)]
    if rpm <= 0:
        return 0.0
    for (r0, t0), (r1, t1) in zip(pts, pts[1:]):
        if rpm <= r1:
            return t0 + (t1 - t0) * (rpm - r0) / (r1 - r0)
    return 0.0


def rpm_to_rad(rpm):
    return rpm * 2 * math.pi / 60.0


def rad_to_rpm(w):
    return w * 60.0 / (2 * math.pi)


class Vehicle:
    def __init__(self, spec=None):
        self.spec = spec or CarSpec()
        self.reset()

    # ------------------------------------------------------------------ state
    def reset(self, x=0.0, z=0.0, heading=0.0, engine_on=False, gear=0,
              handbrake=True):
        self.x, self.z = x, z
        self.y = 0.0
        self.heading = heading      # degrees, 0 = +z (north), 90 = +x (east)
        self.pitch = 0.0            # degrees, +ve = nose up
        self.speed = 0.0            # m/s along heading, -ve = rolling backwards
        self.engine_w = rpm_to_rad(self.spec.idle_rpm) if engine_on else 0.0
        self.engine_on = engine_on
        self.gear = gear
        self.handbrake = handbrake
        self.steer = 0.0            # -1..1 (wheel position)
        self.throttle = self.brake = 0.0
        self.clutch_pedal = 0.0     # 0 released .. 1 floored
        self.clutch_slip = 0.0      # rad/s
        self.accel = 0.0            # m/s^2, for harsh braking detection
        self.yaw_rate = 0.0
        self.events = []            # strings: 'stall', 'grind', 'start', ...
        self.cranking = 0.0
        self.distance = 0.0
        self.time_since_stall = 99.0

    @property
    def rpm(self):
        return rad_to_rpm(self.engine_w)

    @property
    def kmh(self):
        return self.speed * 3.6

    @property
    def clutch_engagement(self):
        """0 = disconnected, 1 = fully locked."""
        s = self.spec
        p = self.clutch_pedal
        if p >= s.bite_start:
            return 0.0
        if p <= s.bite_end:
            return 1.0
        e = (s.bite_start - p) / (s.bite_start - s.bite_end)
        return e * e * (3 - 2 * e)  # smoothstep: soft at the bite point

    def wheel_engine_w(self, gear=None):
        """Engine speed that matches current road speed in a gear (rad/s)."""
        g = self.gear if gear is None else gear
        ratio = self.spec.gear_ratios[g] * self.spec.final_drive
        return self.speed / self.spec.wheel_radius * ratio

    # --------------------------------------------------------------- controls
    def request_gear(self, gear):
        """Driver moves the gear lever. Returns True if it went in."""
        if gear == self.gear:
            return True
        if gear == 0:
            self.gear = 0
            return True
        if self.engine_on and self.clutch_pedal < 0.75:
            self.events.append('grind')
            self.gear = 0
            return False
        if gear == -1 and self.speed > 1.0:
            self.events.append('grind')
            self.gear = 0
            return False
        if gear > 0 and self.speed < -1.0:
            self.events.append('grind')
            self.gear = 0
            return False
        self.gear = gear
        return True

    def try_start_engine(self):
        if self.engine_on:
            return
        coupled = self.gear != 0 and self.clutch_engagement > 0.3
        if coupled:
            # Starting in gear without the clutch: car lurches and stalls.
            self.speed += 0.6 if self.gear > 0 else -0.6
            self.events.append('lurch')
            return
        self.engine_on = True
        self.engine_w = rpm_to_rad(self.spec.idle_rpm)
        self.events.append('start')

    def stop_engine(self):
        if self.engine_on:
            self.engine_on = False
            self.events.append('engine_off')

    # ---------------------------------------------------------------- physics
    def step(self, dt, grade=0.0):
        """Advance physics. grade = slope (rise/run) along the car's heading."""
        sub = 12
        h = dt / sub
        v_before = self.speed
        for _ in range(sub):
            self._substep(h, grade)
        self.accel = (self.speed - v_before) / dt if dt > 0 else 0.0
        self.time_since_stall += dt

        # steering (kinematic bicycle model)
        delta = math.radians(self.steer * self.spec.max_steer_deg)
        # mild understeer at speed so it does not feel twitchy
        delta /= (1.0 + (self.speed / 28.0) ** 2)
        self.yaw_rate = self.speed / self.spec.wheelbase * math.tan(delta)
        self.heading = (self.heading + math.degrees(self.yaw_rate) * dt) % 360
        hr = math.radians(self.heading)
        horiz = self.speed * dt * math.cos(math.atan(grade))
        self.x += math.sin(hr) * horiz
        self.z += math.cos(hr) * horiz
        self.distance += abs(self.speed * dt)

    def _substep(self, h, grade):
        s = self.spec
        m = s.mass
        ratio = s.gear_ratios[self.gear] * s.final_drive

        # ---- engine torque
        t_engine = 0.0
        rpm = self.rpm
        if self.engine_on:
            thr = self.throttle
            # idle controller: opens the throttle a bit when rpm falls
            if rpm < s.idle_rpm + 150:
                idle_thr = min(0.85, (s.idle_rpm + 150 - rpm) / 350.0 + 0.05)
                thr = max(thr, idle_thr)
            if rpm > s.redline_rpm:   # rev limiter
                thr = 0.0
            t_engine = torque_curve(max(rpm, 600)) * thr
        # internal friction / pumping losses
        t_engine -= 6.0 + 0.003 * max(rpm, 0) + (12.0 if not self.engine_on else 0)
        if self.engine_w <= 0 and t_engine < 0:
            t_engine = 0.0

        # ---- clutch
        t_clutch = 0.0
        if self.gear != 0:
            cap = s.clutch_capacity * self.clutch_engagement
            w_in = self.speed / s.wheel_radius * ratio     # gearbox input speed
            slip = self.engine_w - w_in
            self.clutch_slip = slip
            # stiffness limited for numerical stability of the explicit step
            i_car = m * s.wheel_radius ** 2 / (ratio * ratio)
            i_red = 1.0 / (1.0 / s.engine_inertia + 1.0 / i_car)
            k = min(s.clutch_stiffness * (0.2 + 4 * self.clutch_engagement), 0.5 * i_red / h)
            t_clutch = max(-cap, min(cap, slip * k))
        else:
            self.clutch_slip = 0.0

        # engine speed
        self.engine_w += (t_engine - t_clutch) / s.engine_inertia * h
        if self.engine_w < 0:
            self.engine_w = 0.0

        if self.engine_on and self.rpm < s.stall_rpm:
            self.engine_on = False
            self.events.append('stall')
            self.time_since_stall = 0.0

        # ---- vehicle longitudinal forces
        f_drive = t_clutch * ratio * s.driveline_eff / s.wheel_radius
        f_grav = -m * G * math.sin(math.atan(grade))
        v = self.speed
        f_drag = -s.drag_coeff * v * abs(v)
        f_roll = -s.rolling_coeff * m * G * (1 if v > 0 else -1) if abs(v) > 0.05 else 0.0
        f_active = f_drive + f_grav + f_drag + f_roll

        f_brake = self.brake * s.max_brake_force + (s.handbrake_force if self.handbrake else 0.0)
        # brakes are static friction: they can hold the car still
        if abs(v) < 0.05 and abs(f_active) <= f_brake + s.rolling_coeff * m * G:
            self.speed = 0.0
            return
        f_brake_dir = -f_brake * (1 if v > 0 else -1 if v < 0 else (1 if f_active > 0 else -1))
        a = (f_active + f_brake_dir) / (m + 4 * 1.0 / s.wheel_radius ** 2)
        new_v = v + a * h
        # brakes cannot reverse the car's direction
        if f_brake > 0 and v != 0 and (new_v > 0) != (v > 0) and abs(f_active) <= f_brake:
            new_v = 0.0
        self.speed = new_v

    def pop_events(self):
        e, self.events = self.events, []
        return e


if __name__ == '__main__':
    # Quick self-test: move off in first gear by slowly releasing the clutch.
    car = Vehicle()
    car.reset(engine_on=True, handbrake=False)
    car.clutch_pedal = 1.0
    car.request_gear(1)
    t = 0.0
    while t < 12:
        car.clutch_pedal = max(0.0, 1.0 - t / 4.0)      # 4 s clutch release
        car.throttle = 0.25 if t > 1.5 else 0.0
        car.step(1 / 60)
        t += 1 / 60
        if abs(t % 1.0) < 1 / 60:
            print(f"t={t:4.1f}s clutch={car.clutch_pedal:.2f} rpm={car.rpm:5.0f} "
                  f"v={car.kmh:5.1f} km/h events={car.pop_events()}")
    print('--- dump the clutch with no gas ---')
    car.reset(engine_on=True, handbrake=False)
    car.clutch_pedal = 1.0
    car.request_gear(1)
    car.clutch_pedal = 0.0
    for i in range(120):
        car.step(1 / 60)
    print('engine on?', car.engine_on, 'events', car.pop_events())
