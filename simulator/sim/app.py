"""
The simulator application: window, camera, dashboard, menus, sound.
Run with:  python run.py
"""
import math
import os
import sys
import textwrap
import time
from pathlib import Path

from ursina import (Ursina, Entity, Text, Button, Audio, Sky, camera, color, held_keys,
                    window, application, Vec3, lerp, destroy, scene, mouse)
from panda3d.core import Filename

from . import config
from . import world as W
from .inputs import Controls, KeyboardDriver, SerialReader
from .lessons import LESSONS, GEAR_NAMES
from .scene import CarModel, CAR_COLORS, build_world, build_steering_wheel
from .session import FAULTS, Session
from .sounds import ensure_sounds
from .shading import sun_shader, Sun
from .coach import cue as coach_cue

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), 'assets')

KIND_COLORS = {'instruction': color.rgb(1, 1, 1), 'good': color.rgb(0.4, 1, 0.5),
               'hint': color.rgb(1, 0.9, 0.4), 'info': color.rgb(0.8, 0.9, 1),
               'minor': color.rgb(1, 0.7, 0.3), 'serious': color.rgb(1, 0.35, 0.3),
               'dangerous': color.rgb(1, 0.15, 0.15)}

HELP = """KEYBOARD CONTROLS
W or Up : accelerator
S or Down : brake
A D or Left Right : steering
Left Shift or Q : clutch down (hold). Let go = it comes up slowly
E : hold the clutch at the biting point
1-5, R, N : gears (clutch down first!)
Space : handbrake on / off
I : start engine,  O : stop engine
Z / X : left / right indicator (press again to cancel)
H : horn,  B : seatbelt
V : chase / cockpit camera,  M : rear-view mirror
F5 : re-centre the rig's steering,  F1 : help
Esc : pause / menu"""


class Simulator:
    def __init__(self, autotest=None):
        self.app = Ursina(title='Driving Lesson Simulator', size=config.WINDOW_SIZE,
                          fullscreen=config.FULLSCREEN, development_mode=False, borderless=False)
        window.color = color.rgb(0.55, 0.75, 0.95)
        window.fps_counter.enabled = False
        window.exit_button.visible = False
        camera.fov = 70
        camera.clip_plane_far = 1500
        self.autotest = autotest
        self.beginner = config.BEGINNER_MODE
        self.easy = config.EASY_MODE
        self.coach_on = config.COACH
        self._ui_shader = Entity.default_shader
        self.serial = SerialReader()
        if config.USE_SERIAL:
            self.serial.start()
        self.kb = KeyboardDriver()
        self.steer_offset = 0.0
        self.kb_indicator = None
        self.kb_handbrake_toggle = False
        self.hw_seen = {'handbrake': False, 'left': False, 'right': False, 'aux': False}
        self.prev_buttons = 0
        self.cockpit = config.START_IN_COCKPIT_VIEW
        self.session = None
        self.lesson_index = 0
        self.ui = []           # menu / report entities
        self.world_entities_marker = None
        self.mirror_on = True
        self.blink_t = 0.0
        self.paused_menu = None
        self.toasts = []
        self._load_sounds()
        self.sky = Sky(texture='sky_default')
        self._build_hud()
        self.hud_root.enabled = False
        self.show_menu()
        # hook into Ursina's per-frame update and key events
        self.ticker = Entity(update=self.update, input=self.input)

    # ------------------------------------------------------------- sounds
    def _load_sounds(self):
        self.snd = {}
        if not config.ENGINE_SOUND:
            return
        try:
            folder = ensure_sounds(os.path.join(ASSETS, 'sounds'))
            for name in ('tick', 'ding', 'fault', 'stall', 'grind', 'start', 'finish', 'crash'):
                self.snd[name] = os.path.join(folder, name + '.wav')
            self.engine_audio = Audio(Path(folder) / 'engine.wav',
                                      loop=True, autoplay=False, volume=0.0)
            self.horn_audio = Audio(Path(folder) / 'horn.wav',
                                    loop=True, autoplay=False, volume=0.0)
        except Exception as e:  # no audio device etc.
            print('sound disabled:', e)
            self.snd = {}

    def play(self, name, volume=0.7):
        p = self.snd.get(name)
        if not p:
            return
        try:
            Audio(Path(p), volume=volume, auto_destroy=True)
        except Exception:
            pass

    # ------------------------------------------------------------------ HUD
    def _build_hud(self):
        ar = window.aspect_ratio
        r = self.hud_root = Entity(parent=camera.ui)
        # dashboard panel
        Entity(parent=r, model='quad', color=color.rgba(0, 0, 0, 0.55), position=(0, -0.43), scale=(1.25, 0.15))
        self.t_speed = Text(parent=r, text='0', position=(-0.5, -0.38), origin=(0, 0), scale=3.2)
        Text(parent=r, text='km/h', position=(-0.5, -0.455), origin=(0, 0), scale=0.9, color=color.light_gray)
        self.t_gear = Text(parent=r, text='N', position=(-0.33, -0.39), origin=(0, 0), scale=3.6, color=color.rgb(0.4, 0.9, 1))
        Text(parent=r, text='gear', position=(-0.33, -0.455), origin=(0, 0), scale=0.9, color=color.light_gray)
        # rpm bar
        Entity(parent=r, model='quad', color=color.rgba(1, 1, 1, 0.15), origin=(-0.5, 0), position=(-0.22, -0.40), scale=(0.42, 0.03))
        self.rpm_bar = Entity(parent=r, model='quad', color=color.rgb(0.2, 0.9, 0.4), origin=(-0.5, 0), position=(-0.22, -0.40), scale=(0.0, 0.03))
        Entity(parent=r, model='quad', color=color.rgba(1, 0.1, 0.1, 0.6), origin=(-0.5, 0), position=(-0.22 + 0.42 * 5000 / 7000, -0.40), scale=(0.42 * 2000 / 7000, 0.03), z=0.01)
        for k in range(8):
            Text(parent=r, text=str(k), position=(-0.22 + 0.42 * k * 1000 / 7000, -0.37), origin=(0, 0), scale=0.7, color=color.light_gray)
        self.t_rpm = Text(parent=r, text='0 rpm', position=(-0.22, -0.44), origin=(-0.5, 0), scale=0.9)
        self.t_status = Text(parent=r, text='', position=(-0.05, -0.44), origin=(-0.5, 0), scale=0.9, color=color.rgb(1, 0.4, 0.3))
        # indicators and lamps
        self.t_left = Entity(parent=r, model='quad', texture='arrow_right', rotation_z=180, position=(0.27, -0.39), scale=0.04, color=color.rgb(0.2, 0.3, 0.2))
        self.t_right = Entity(parent=r, model='quad', texture='arrow_right', position=(0.37, -0.39), scale=0.04, color=color.rgb(0.2, 0.3, 0.2))
        self.t_hb = Text(parent=r, text='(P)', position=(0.32, -0.45), origin=(0, 0), scale=1.2, color=color.rgb(1, 0.2, 0.2))
        self.t_belt = Text(parent=r, text='BELT', position=(0.25, -0.45), origin=(0, 0), scale=0.9, color=color.rgb(1, 0.2, 0.2))
        self.t_eng = Text(parent=r, text='ENG', position=(0.39, -0.45), origin=(0, 0), scale=0.9, color=color.rgb(1, 0.6, 0))
        # big pedal diagram (bottom right): fill = how far pressed, glow = coach wants it
        self.pedals = {}
        for i, (key, label, col) in enumerate((('clutch', 'CLUTCH', color.rgb(0.3, 0.6, 1)), ('brake', 'BRAKE', color.rgb(1, 0.3, 0.3)),
                                               ('throttle', 'GAS', color.rgb(0.3, 1, 0.4)))):
            x = 0.69 + i * 0.07
            frame = Entity(parent=r, model='quad', color=color.rgb(0.35, 0.35, 0.38), position=(x, -0.415, 0.02), scale=(0.062, 0.125))
            Entity(parent=r, model='quad', color=color.rgb(0.08, 0.08, 0.09), position=(x, -0.415, 0.01), scale=(0.05, 0.112))
            fill = Entity(parent=r, model='quad', color=col, origin=(0, -0.5), position=(x, -0.471, 0), scale=(0.05, 0.0))
            Text(parent=r, text=label, position=(x, -0.492), origin=(0, 0), scale=0.7)
            act = Text(parent=r, text='', position=(x, -0.333), origin=(0, 0), scale=1.0, color=color.yellow)
            self.pedals[key] = (frame, fill, act)
        self.bite_mark = Entity(parent=r, model='quad', color=color.yellow, position=(0.69, -0.47, -0.01), scale=(0.06, 0.004))
        Entity(parent=r, model='quad', color=color.rgba(0, 0, 0, 0.45), position=(0.76, -0.41, 0.03), scale=(0.24, 0.19))
        # gear H diagram (bottom left)
        self.gear_slots = {}
        cols = (-0.855, -0.805, -0.755)
        Entity(parent=r, model='quad', color=color.rgba(0, 0, 0, 0.45), position=(-0.805, -0.41, 0.03), scale=(0.15, 0.17))
        Entity(parent=r, model='quad', color=color.rgb(0.5, 0.5, 0.55), position=(-0.805, -0.41, 0.02), scale=(0.1, 0.006))
        for cx in cols:
            Entity(parent=r, model='quad', color=color.rgb(0.5, 0.5, 0.55), position=(cx, -0.41, 0.02), scale=(0.006, 0.1))
        for g, (cx, cy) in {1: (cols[0], -0.355), 2: (cols[0], -0.465), 3: (cols[1], -0.355), 4: (cols[1], -0.465),
                            5: (cols[2], -0.355), -1: (cols[2], -0.465), 0: (cols[1], -0.41)}.items():
            dot = Entity(parent=r, model='circle', color=color.rgb(0.2, 0.2, 0.22), position=(cx, cy, 0.01), scale=0.036)
            Text(parent=r, text=GEAR_NAMES[g], position=(cx, cy, 0), origin=(0, 0), scale=0.9)
            self.gear_slots[g] = dot
        # coach prompt (bottom centre, above the dashboard)
        self.cue_bg = Entity(parent=r, model='quad', color=color.rgba(0.05, 0.05, 0.08, 0.72), position=(0, -0.29, 0.01), scale=(1.05, 0.07))
        self.t_cue = Text(parent=r, text=' ', position=(0, -0.29), origin=(0, 0), scale=1.75, color=color.yellow)
        self.steer_dot = Entity(parent=r, model='quad', color=color.white, position=(0.0, -0.475), scale=(0.01, 0.015))
        Entity(parent=r, model='quad', color=color.rgba(1, 1, 1, 0.2), position=(0.0, -0.475), scale=(0.3, 0.004))
        # speed limit badge
        Entity(parent=r, model='circle', color=color.rgb(0.85, 0.05, 0.05), position=(-0.66, -0.41, 0.02), scale=0.075)
        Entity(parent=r, model='circle', color=color.white, position=(-0.66, -0.41, 0.01), scale=0.056)
        self.t_limit = Text(parent=r, text='40', position=(-0.66, -0.41, -0.01), origin=(0, 0), scale=1.2, color=color.black)

        # lesson title / instruction
        Entity(parent=r, model='quad', color=color.rgba(0, 0, 0, 0.45), origin=(-0.5, 0.5),
               position=(-ar / 2 + 0.008, 0.492), scale=(0.74, 0.1))
        self.t_title = Text(parent=r, text='', position=(-ar / 2 + 0.02, 0.48), origin=(-0.5, 0.5), scale=1.1, color=color.rgb(1, 0.95, 0.6))
        self.t_score = Text(parent=r, text='', position=(-ar / 2 + 0.02, 0.445), origin=(-0.5, 0.5), scale=0.9)
        self.t_input = Text(parent=r, text='', position=(-ar / 2 + 0.02, 0.415), origin=(-0.5, 0.5), scale=0.8, color=color.light_gray)
        self.instr_bg = Entity(parent=r, model='quad', color=color.rgba(0, 0, 0, 0.55), position=(0, 0.322), scale=(1.2, 0.05))
        self.t_instr = Text(parent=r, text=' ', position=(0, 0.322), origin=(0, 0), scale=1.05)
        self.t_step = Text(parent=r, text='', position=(0.59, 0.29), origin=(0.5, 0), scale=0.75, color=color.light_gray)
        self.t_toasts = [Text(parent=r, text='', position=(0, -0.19 + i * 0.035), origin=(0, 0), scale=1.0) for i in range(4)]
        self.t_help = Text(parent=r, text=HELP, position=(-0.42, 0.2), origin=(-0.5, 0.5), scale=0.95,
                           background=True, enabled=False)
        # mirror frame
        self.mirror_frame = Entity(parent=r, model='quad', color=color.rgb(0.05, 0.05, 0.05),
                                   position=(0, 0.42), scale=(0.24 * ar + 0.012, 0.12 + 0.012), z=1)
        # minimap
        self._build_minimap(r)

    def _build_minimap(self, r):
        ar = window.aspect_ratio
        self.map_x0, self.map_z0, self.map_x1, self.map_z1 = -40, -710, 480, 720
        mh = 0.5
        self.map_s = mh / (self.map_z1 - self.map_z0)
        mw = (self.map_x1 - self.map_x0) * self.map_s
        self.map_origin = (ar / 2 - mw - 0.02, 0.48 - mh)
        self.map_root = Entity(parent=r)
        Entity(parent=self.map_root, model='quad', color=color.rgba(0, 0, 0, 0.45), origin=(-0.5, -0.5),
               position=self.map_origin, scale=(mw, mh))
        for (x0, z0, x1, z1) in W.ROAD_RECTS + [W.LOT_RECT]:
            (u0, v0), (u1, v1) = self._map_uv(x0 - 2, z0 - 2), self._map_uv(x1 + 2, z1 + 2)
            Entity(parent=self.map_root, model='quad', color=color.rgb(0.75, 0.75, 0.75), origin=(-0.5, -0.5),
                   position=(u0, v0), scale=(u1 - u0, v1 - v0), z=-0.01)
        self.map_route = Entity(parent=self.map_root)
        self.map_target = Entity(parent=self.map_root, model='circle', color=color.yellow, scale=0.014, z=-0.03)
        self.map_car = Entity(parent=self.map_root, model='circle', color=color.red, scale=0.013, z=-0.04)

    def _map_uv(self, x, z):
        return (self.map_origin[0] + (x - self.map_x0) * self.map_s,
                self.map_origin[1] + (z - self.map_z0) * self.map_s)

    def _draw_route(self):
        for c in list(self.map_route.children):
            destroy(c)
        s = self.session
        if not s or not s.route:
            return
        R = s.route
        for a, b in zip(R[max(0, s.route_k - 1):], R[max(1, s.route_k):]):
            (ax, az), (bx, bz) = W.NODES[a], W.NODES[b]
            (u0, v0), (u1, v1) = self._map_uv(min(ax, bx) - 3, min(az, bz) - 3), self._map_uv(max(ax, bx) + 3, max(az, bz) + 3)
            Entity(parent=self.map_route, model='quad', color=color.rgb(0.2, 0.9, 0.3), origin=(-0.5, -0.5),
                   position=(u0, v0), scale=(u1 - u0, v1 - v0), z=-0.02)
        self._route_drawn = (tuple(R), s.route_k)

    # --------------------------------------------------------------- menus
    def clear_ui(self):
        for e in self.ui:
            destroy(e)
        self.ui = []

    def show_menu(self):
        self.clear_ui()
        self.end_session()
        mouse.locked = False
        bg = Entity(parent=camera.ui, model='quad', color=color.rgb(0.08, 0.1, 0.14), scale=(3, 2), z=1)
        self.ui.append(bg)
        self.ui.append(Text(parent=camera.ui, text='DRIVING LESSON SIMULATOR', position=(0, 0.43), origin=(0, 0),
                            scale=2.4, color=color.rgb(1, 0.85, 0.3)))
        side = 'LEFT' if config.DRIVE_ON_LEFT else 'RIGHT'
        self.ui.append(Text(parent=camera.ui, text=f'Manual car  -  keep {side}  -  town limit {config.TOWN_SPEED_LIMIT_KMH} km/h',
                            position=(0, 0.37), origin=(0, 0), scale=1.0, color=color.light_gray))
        self.t_menu_input = Text(parent=camera.ui, text='', position=(0, 0.33), origin=(0, 0), scale=0.9)
        self.ui.append(self.t_menu_input)
        desc = Text(parent=camera.ui, text='Pick a lesson. Start with lesson 1 if you have never driven a manual car.',
                    position=(0.08, 0.2), origin=(-0.5, 0.5), scale=1.0, wordwrap=38)
        self.ui.append(desc)
        for i, mk in enumerate(LESSONS):
            lesson = mk()
            b = Button(parent=camera.ui, text=lesson.title, position=(-0.3, 0.24 - i * 0.062), scale=(0.62, 0.052),
                       color=color.rgb(0.18, 0.24, 0.34), highlight_color=color.rgb(0.25, 0.4, 0.6), text_size=0.9)
            b.text_entity.origin = (-0.5, 0)
            b.text_entity.x = -0.46
            b.on_click = (lambda idx=i: self.start_lesson(idx))
            b.on_mouse_enter = (lambda l=lesson: setattr(desc, 'text', l.title + '\n\n' + textwrap.fill(l.summary, 44)))
            self.ui.append(b)
        q = Button(parent=camera.ui, text='Quit', position=(-0.3, 0.24 - len(LESSONS) * 0.062 - 0.03), scale=(0.2, 0.05),
                   color=color.rgb(0.35, 0.12, 0.12))
        q.on_click = application.quit
        self.ui.append(q)
        for i, (label, attr, note) in enumerate((
                ('EASY mode (4 pots: auto gears, engine always on)', 'easy', ''),
                ('Beginner mode (automatic clutch)', 'beginner', 'lessons 1-2 always use the real clutch'),
                ('On-screen coach (big prompts)', 'coach_on', ''))):
            on = getattr(self, attr)
            t = Button(parent=camera.ui, text=f'{label}:  {"ON" if on else "OFF"}', position=(0.33, 0.02 - i * 0.065),
                       scale=(0.52, 0.052), text_size=0.85,
                       color=color.rgb(0.12, 0.42, 0.22) if on else color.rgb(0.3, 0.3, 0.33))
            t.on_click = (lambda a=attr: (setattr(self, a, not getattr(self, a)), self.show_menu()))
            self.ui.append(t)
        self.ui.append(Text(parent=camera.ui, text='(lessons 1-2 teach the manual clutch and gears, so easy/beginner mode skips them)', position=(0.33, -0.19),
                            origin=(0, 0), scale=0.7, color=color.rgb(0.6, 0.65, 0.7)))
        self.ui.append(Text(parent=camera.ui, text=HELP, position=(0.08, -0.15), origin=(-0.5, 0.5), scale=0.7,
                            color=color.rgb(0.7, 0.75, 0.8)))

    def start_lesson(self, idx):
        self.clear_ui()
        self.end_session()
        self.lesson_index = idx
        lesson = LESSONS[idx]()
        self.session = Session(lesson, beginner=self.beginner, easy=self.easy)
        self.world_root = Entity()
        before = set(scene.entities)
        Entity.default_shader = sun_shader
        self.sun = Sun(application.base.render, shadows=config.SHADOWS)
        sun_shader.default_input['shadows_on'] = 1.0 if config.SHADOWS else 0.0
        self.signal_heads = build_world(lesson)
        self.player = CarModel(CAR_COLORS[0])
        self.ai_models = []
        if self.session.traffic:
            for c in self.session.traffic.cars:
                m = CarModel(CAR_COLORS[1 + c.color_index % (len(CAR_COLORS) - 1)])
                self.ai_models.append(m)
        self._make_cockpit()
        self._make_mirror()
        # navigation sign floating over the next junction: an arrow in the
        # sign's local XY plane, the sign turned to face the driver
        self.nav_arrow = Entity()
        self.nav_arrow_shape = Entity(parent=self.nav_arrow)
        green = color.rgb(0.15, 0.95, 0.3)
        Entity(parent=self.nav_arrow_shape, model='cube', color=green, position=(-0.4, 0, 0), scale=(2.6, 0.6, 0.2))
        for side in (-1, 1):
            Entity(parent=self.nav_arrow_shape, model='cube', color=green, position=(0.75, side * 0.42, 0),
                   rotation_z=side * 45, scale=(1.4, 0.55, 0.2))
        Entity.default_shader = self._ui_shader
        self.world_entities = [e for e in scene.entities if e not in before]
        self.hud_root.enabled = True
        self.t_title.text = lesson.title
        self.t_limit.text = str(lesson.speed_limit)
        self.kb = KeyboardDriver()
        self.kb_indicator = None
        self.kb_handbrake_toggle = self.session.car.handbrake
        self._route_drawn = None
        self.toasts = []
        car = self.session.car
        self.cam_heading = car.heading
        self.session_start_real = time.time()

    def end_session(self):
        if getattr(self, 'sun', None):
            self.sun.destroy(application.base.render)
            self.sun = None
        if getattr(self, 'world_entities', None):
            for e in self.world_entities:
                try:
                    destroy(e)
                except Exception:
                    pass
            self.world_entities = []
        if getattr(self, 'mirror_cam', None):
            self.mirror_cam.removeNode()
            base = application.base
            base.win.removeDisplayRegion(self.mirror_region)
            self.mirror_cam = None
        if getattr(self, 'engine_audio', None):
            self.engine_audio.volume = 0
            self.engine_audio.stop()
        self.session = None
        if hasattr(self, 'hud_root'):
            self.hud_root.enabled = False
        camera.parent = scene
        if self.paused_menu:
            for e in self.paused_menu:
                destroy(e)
            self.paused_menu = None

    def _make_cockpit(self):
        car = self.player
        seat_x = 0.37 if config.DRIVE_ON_LEFT else -0.37
        self.seat_x = seat_x
        self.cockpit_root = Entity(parent=car)
        Entity(parent=self.cockpit_root, model='cube', color=color.rgb(0.12, 0.12, 0.13), position=(0, 0.95, 0.95), scale=(1.6, 0.25, 0.5))
        Entity(parent=self.cockpit_root, model='cube', color=color.rgb(0.05, 0.05, 0.05), position=(seat_x, 1.08, 0.82), scale=(0.45, 0.1, 0.05))
        self.wheel = build_steering_wheel(self.cockpit_root)
        self.wheel.position = (seat_x, 0.98, 0.72)
        self.wheel.rotation_x = -20
        self.wheel_spin = self.wheel  # rotation_z = steering
        self.cockpit_root.enabled = self.cockpit

    def _make_mirror(self):
        base = application.base
        self.mirror_cam = None
        try:
            region = (0.5 - 0.12, 0.5 + 0.12, 0.92 - 0.06, 0.92 + 0.06)
            self.mirror_region = None
            cam_np = base.makeCamera(base.win, displayRegion=region, sort=25)
            self.mirror_region = cam_np.node().getDisplayRegion(0)
            self.mirror_region.setClearDepthActive(True)
            self.mirror_region.setClearColorActive(True)
            self.mirror_region.setClearColor((0.6, 0.75, 0.9, 1))
            lens = cam_np.node().getLens()
            ar = window.aspect_ratio * 0.24 / 0.12
            lens.setAspectRatio(ar)
            lens.setFov(55, 55 / ar)
            lens.setNearFar(0.3, 600)
            cam_np.reparentTo(self.player)
            cam_np.setPos(0, 1.3, -2.15)
            cam_np.setHpr(180, -3, 0)
            self.mirror_cam = cam_np
        except Exception as e:
            print('mirror disabled:', e)
            self.mirror_cam = None
        self._mirror_active(self.mirror_on)

    def _mirror_active(self, on):
        if getattr(self, 'mirror_cam', None):
            self.mirror_region.setActive(on)
        self.mirror_frame.enabled = on and getattr(self, 'mirror_cam', None) is not None

    @staticmethod
    def _fwd(h):
        hx, hz = W.heading_vec(h)
        return hx, 0, hz

    # --------------------------------------------------------------- inputs
    def gather_controls(self, dt):
        ctl = Controls()
        keys = lambda k: bool(held_keys[k])
        self.kb.update(dt, keys)
        ctl.steer, ctl.throttle, ctl.brake, ctl.clutch = self.kb.steer, self.kb.throttle, self.kb.brake, self.kb.clutch
        ctl.horn = keys('h')
        hw = self.serial.latest if self.serial.connected else None
        easy = bool(self.session and self.session.easy)
        if hw:
            st = hw['steer'] * (-1 if config.INVERT_STEER else 1) - self.steer_offset
            if abs(st) < config.STEER_DEADZONE:
                st = 0.0
            ctl.steer = max(-1, min(1, st))
            dz = config.PEDAL_DEADZONE
            norm = lambda v: 0.0 if v < dz else min(1.0, (v - dz) / (1 - dz))
            ctl.throttle = max(norm(hw['throttle']), self.kb.throttle)
            ctl.brake = max(norm(hw['brake']), self.kb.brake)
            ctl.clutch = max(norm(hw['clutch']), self.kb.clutch)
            ctl.gear = None if easy else hw['gear']
            b = 0 if easy else hw['buttons']     # easy mode: ignore buttons / joystick / gear
            if b & 1 and not self.prev_buttons & 1:
                ctl.ignition = True
            ctl.horn = ctl.horn or bool(b & 8)
            for bit, name in ((2, 'left'), (4, 'right'), (16, 'handbrake'), (32, 'aux')):
                if b & bit:
                    self.hw_seen[name] = True
            if self.hw_seen['handbrake']:
                ctl.handbrake = bool(b & 16)
            ctl.left_ind, ctl.right_ind = bool(b & 2), bool(b & 4)
            ctl.aux = bool(b & 32)
            self.prev_buttons = b
        return ctl

    def input(self, key):
        s = self.session
        if key == 'escape':
            if s and not s.finished:
                self.toggle_pause()
            elif s and s.finished:
                self.show_menu()
            return
        if key == 'f1':
            self.t_help.enabled = not self.t_help.enabled
        if not s or s.finished or s.paused:
            return
        car = s.car
        if s.easy and key in ('b', 'i', 'o', 'space', '1', '2', '3', '4', '5', 'r', 'n', '0'):
            return          # easy mode: no seatbelt / ignition / handbrake / gear keys
        if key == 'v':
            self.cockpit = not self.cockpit
        elif key == 'm':
            self.mirror_on = not self.mirror_on
            self._mirror_active(self.mirror_on)
        elif key == 'b':
            s.seatbelt = not s.seatbelt
            self.play('tick', 0.6)
        elif key == 'i':
            self._kb_ignition = True
        elif key == 'o':
            car.stop_engine()
        elif key == 'space':
            if not self.hw_seen['handbrake'] or not self.serial.connected:
                car.handbrake = not car.handbrake
                self.play('tick', 0.5)
        elif key == 'z':
            self.kb_indicator = None if self.kb_indicator == 'left' else 'left'
        elif key == 'x':
            self.kb_indicator = None if self.kb_indicator == 'right' else 'right'
        elif key == 'f5' and self.serial.latest:
            self.steer_offset = self.serial.latest['steer']
            s.say('Steering re-centred', 'info')
        elif key in ('1', '2', '3', '4', '5', 'r', 'n', '0'):
            hw = self.serial.latest if self.serial.connected else None
            if hw and hw['gear'] is not None:
                s.say('Use the gear lever on the rig', 'hint')
                return
            g = {'r': -1, 'n': 0, '0': 0}.get(key)
            g = int(key) if g is None else g
            s.request_gear(g)

    def toggle_pause(self):
        s = self.session
        if self.paused_menu:
            for e in self.paused_menu:
                destroy(e)
            self.paused_menu = None
            s.paused = False
            self._mirror_active(self.mirror_on)
            return
        s.paused = True
        self._mirror_active(False)
        items = []
        items.append(Entity(parent=camera.ui, model='quad', color=color.rgba(0, 0, 0, 0.7), scale=(0.6, 0.5), z=-1))
        items.append(Text(parent=camera.ui, text='PAUSED', position=(0, 0.18), origin=(0, 0), scale=2, z=-1.1))
        for i, (label, fn) in enumerate((('Resume', self.toggle_pause),
                                          ('Finish & see report', lambda: (self.toggle_pause(), s.finish(aborted=s.lesson.key != 'free'))),
                                          ('Restart lesson', lambda: self.start_lesson(self.lesson_index)),
                                          ('Main menu', self.show_menu))):
            b = Button(parent=camera.ui, text=label, position=(0, 0.08 - i * 0.075), scale=(0.4, 0.06), z=-1.1,
                       color=color.rgb(0.2, 0.28, 0.4))
            b.on_click = fn
            items.append(b)
        self.paused_menu = items

    # -------------------------------------------------------------- update
    def update(self):
        from ursina import time as utime
        dt = min(utime.dt, 0.05)
        if self.autotest:
            self.autotest(self, dt)
        if hasattr(self, 't_menu_input') and self.t_menu_input and not self.session:
            self.t_menu_input.text = self._input_status()
        s = self.session
        if not s:
            return
        if s.finished:
            if not self.ui:
                self.show_report()
            self._engine_sound(0)
            return
        ctl = self.gather_controls(dt)
        if getattr(self, '_kb_ignition', False):
            ctl.ignition = True
            self._kb_ignition = False
        # indicators / seatbelt: hardware levels or keyboard toggles
        hw_ind = 'left' if ctl.left_ind else 'right' if ctl.right_ind else None
        s.indicator = hw_ind or self.kb_indicator
        if self.serial.connected and self.hw_seen['aux'] and ctl.aux:
            s.seatbelt = True
        was_on = s.car.engine_on
        s.update(dt, ctl)
        if not was_on and s.car.engine_on and self.snd:
            self.engine_audio.play()
        for name in s.sounds:
            if name in ('fault',):
                self.play('fault', 0.5)
            elif name in ('ding', 'stall', 'grind', 'start', 'finish'):
                self.play(name, 0.6)
            elif name == 'horn_other':
                pass
        if any(k == 'crash_building' or k == 'crash_car' or k == 'parked_car' for _, k in s.faults[-1:]) and s.sounds:
            if 'fault' in s.sounds:
                self.play('crash', 0.8)
        s.sounds.clear()
        for text, kind in s.messages:
            if kind == 'instruction':
                continue
            self.toasts.append([text, kind, 4.5])
        s.messages.clear()
        self._update_visuals(dt, ctl)

    def _input_status(self):
        if self.serial.connected:
            return f'Controller: STM32 on {self.serial.port_name}  ({self.serial.lines_ok} samples)'
        return f'Controller: keyboard  (STM32: {self.serial.status})'

    def _engine_sound(self, rpm, load=0.0):
        if not self.snd:
            return
        a = self.engine_audio
        if rpm < 100:
            a.volume = 0
            return
        a.pitch = max(0.4, rpm / 1200.0)
        a.volume = 0.25 + 0.35 * load

    def _update_visuals(self, dt, ctl):
        s = self.session
        car = s.car
        self.blink_t += dt
        blink = (self.blink_t % 0.7) < 0.38
        # player car
        self.player.place(car.x, car.y, car.z, car.heading, car.pitch)
        self.player.animate(car.speed, car.steer, dt)
        self.sun.follow(car.x, car.z)
        self.player.set_lights(braking=car.brake > 0.05, reversing=car.gear == -1,
                               left=s.indicator == 'left' and blink, right=s.indicator == 'right' and blink)
        if s.indicator and blink and not getattr(self, '_last_blink', False):
            self.play('tick', 0.35)
        self._last_blink = bool(s.indicator and blink)
        # AI cars
        if s.traffic:
            for m, c in zip(self.ai_models, s.traffic.cars):
                m.place(c.x, 0, c.z, c.heading)
                m.animate(c.speed, 0, dt)
                m.set_lights(braking=c.brake_light)
        for h in self.signal_heads:
            h.update(s.lights)
        # navigation arrow above the next junction
        t = s.route_target()
        if t and t[1] != 'end':
            node, kind, dist = t
            nx, nz = W.NODES[node]
            R, k = s.route, s.route_k
            self.nav_arrow.enabled = True
            self.nav_arrow.position = (nx, 3.4 + math.sin(self.blink_t * 3) * 0.2, nz)
            self.nav_arrow.rotation = (0, W.heading_between(R[k - 1], node), 0)
            # arrow points right (+x) by default
            self.nav_arrow_shape.rotation_z = {'left': 180, 'right': 0, 'straight': -90}.get(kind, -90)
            self.nav_arrow.scale = 1.6
            self.map_target.enabled = True
            self.map_target.position = (*self._map_uv(nx, nz), -0.03)
        else:
            self.nav_arrow.enabled = False
            self.map_target.enabled = False
        if s.route and self._route_drawn != (tuple(s.route), s.route_k):
            self._draw_route()
        self.map_car.position = (*self._map_uv(car.x, car.z), -0.04)

        # camera
        fx, _, fz = self._fwd(car.heading)
        for e in self.player.cabin_parts:
            e.enabled = not self.cockpit
        if self.cockpit:
            self.cockpit_root.enabled = True
            camera.parent = self.player
            camera.position = (self.seat_x, 1.32, 0.05)
            camera.rotation = (6, 0, 0)
            camera.fov = 75
            self.wheel.rotation_z = -ctl.steer * 450
        else:
            self.cockpit_root.enabled = False
            if camera.parent != scene:
                camera.parent = scene
            # chase camera: trails behind, smoothed heading, never rolls
            dh = (car.heading - self.cam_heading + 540) % 360 - 180
            self.cam_heading = (self.cam_heading + dh * min(1.0, dt * 3.0)) % 360
            cx, _, cz = self._fwd(self.cam_heading)
            camera.position = (car.x - cx * 7.5, car.y + 2.9, car.z - cz * 7.5)
            camera.rotation = (12 - car.pitch * 0.5, self.cam_heading, 0)
            camera.fov = 70

        # HUD
        self.t_speed.text = f'{abs(car.kmh):.0f}'
        self.t_speed.color = color.rgb(1, 0.3, 0.3) if abs(car.kmh) > s.lesson.speed_limit + 3 else color.white
        self.t_gear.text = (('R' if s._dir < 0 else 'D') + (GEAR_NAMES[car.gear] if car.gear > 0 else '')) if s.easy else GEAR_NAMES[car.gear]
        rpm = car.rpm
        self.rpm_bar.scale_x = 0.42 * min(rpm, 7000) / 7000
        self.rpm_bar.color = color.rgb(1, 0.2, 0.2) if rpm > 5000 else color.rgb(1, 0.8, 0.2) if rpm > 3500 else color.rgb(0.2, 0.9, 0.4)
        self.t_rpm.text = f'{rpm:4.0f} rpm'
        status = []
        if not car.engine_on:
            status.append('ENGINE OFF - press I' if car.time_since_stall > 3 else 'STALLED!')
        if car.engine_on and car.gear != 0 and 0.05 < car.clutch_engagement < 0.95:
            status.append('clutch slipping (biting point)')
        self.t_status.text = '   '.join(status)
        self.t_status.color = color.rgb(1, 0.4, 0.3) if not car.engine_on else color.rgb(1, 0.9, 0.4)
        off = color.rgb(0.2, 0.3, 0.2)
        self.t_left.color = color.rgb(0.2, 1, 0.3) if s.indicator == 'left' and blink else off
        self.t_right.color = color.rgb(0.2, 1, 0.3) if s.indicator == 'right' and blink else off
        self.t_hb.enabled = car.handbrake
        self.t_belt.enabled = not s.seatbelt
        self.t_eng.enabled = not car.engine_on
        cue = coach_cue(s, self.serial.connected) if self.coach_on else None
        pulse = 0.5 + 0.5 * math.sin(self.blink_t * 8)
        for key, val in (('clutch', car.clutch_pedal), ('brake', car.brake), ('throttle', car.throttle)):
            frame, fill, act = self.pedals[key]
            fill.scale_y = 0.112 * val
            hot = cue is not None and cue['pedal'] == key
            frame.color = lerp(color.rgb(0.35, 0.35, 0.38), color.rgb(1, 0.9, 0.1), pulse) if hot else color.rgb(0.35, 0.35, 0.38)
            act.text = cue['action'] if hot and cue['action'] else ''
        sp = car.spec
        self.bite_mark.y = -0.471 + 0.112 * (sp.bite_start + sp.bite_end) / 2
        self.bite_mark.enabled = not s.auto_clutch
        for g, dot in self.gear_slots.items():
            if g == car.gear:
                dot.color = color.rgb(0.15, 0.6, 0.9)
            elif cue is not None and cue['gear'] == g:
                dot.color = lerp(color.rgb(0.2, 0.2, 0.22), color.rgb(0.2, 0.95, 0.35), pulse)
            else:
                dot.color = color.rgb(0.2, 0.2, 0.22)
        if cue:
            self.cue_bg.enabled = self.t_cue.enabled = True
            self.t_cue.text = cue['text']
            self.t_cue.color = color.rgb(1, 0.35, 0.3) if cue['urgent'] else color.rgb(1, 0.92, 0.35)
            self.cue_bg.scale_x = max(0.5, len(cue['text']) * 0.0175 + 0.06)
        else:
            self.cue_bg.enabled = self.t_cue.enabled = False
        self.steer_dot.x = 0.15 * ctl.steer
        c = s.counts()
        self.t_score.text = f'Faults  minor {c["minor"]}  serious {c["serious"]}  dangerous {c["dangerous"]}   |   score {s.score()}'
        self.t_input.text = self._input_status() + ('   |   AUTO CLUTCH' if s.auto_clutch else '') + \
            ('   |   F1 help' if not self.t_help.enabled else '')
        self.t_instr.text = s.instruction()
        n = len(s.lesson.steps)
        self.t_step.text = f'step {min(s.step_index + 1, n)} / {n}' if n > 1 else ''
        # toasts
        self.toasts = [t for t in self.toasts if t[2] > 0][-4:]
        for i, tt in enumerate(self.t_toasts):
            idx = len(self.toasts) - 1 - i
            if idx >= 0:
                text, kind, life = self.toasts[idx]
                tt.text = text
                tt.color = KIND_COLORS.get(kind, color.white)
                tt.alpha = min(1, life)
            else:
                tt.text = ''
        for t in self.toasts:
            t[2] -= dt
        # sound
        self._engine_sound(rpm if car.engine_on else 0, car.throttle)
        if self.snd:
            self.horn_audio.volume = 0.5 if ctl.horn else 0
            if ctl.horn and not self.horn_audio.playing:
                self.horn_audio.play()

    # -------------------------------------------------------------- report
    def show_report(self):
        s = self.session
        r = s.result
        self.hud_root.enabled = False
        self._mirror_active(False)
        bg = Entity(parent=camera.ui, model='quad', color=color.rgba(0.05, 0.07, 0.1, 0.92), scale=(1.3, 0.92), z=-1)
        self.ui.append(bg)
        if r['aborted']:
            head, col = 'LESSON ENDED', color.rgb(0.8, 0.8, 0.8)
        elif r['passed']:
            head, col = 'PASSED', color.rgb(0.3, 1, 0.4)
        else:
            head, col = 'NOT YET - KEEP PRACTISING', color.rgb(1, 0.45, 0.3)
        self.ui.append(Text(parent=camera.ui, text=s.lesson.title, position=(0, 0.41), origin=(0, 0), scale=1.4, z=-1.1))
        self.ui.append(Text(parent=camera.ui, text=head, position=(0, 0.35), origin=(0, 0), scale=2.4, color=col, z=-1.1))
        c = r['counts']
        mins, secs = divmod(int(r['time']), 60)
        lines = [f'Score {r["score"]}/100     time {mins}:{secs:02d}     top speed {r["max_kmh"]:.0f} km/h',
                 f'Minor faults {c["minor"]} (max {s.lesson.max_minors})    Serious {c["serious"]}    Dangerous {c["dangerous"]}', '']
        lines += r['extra']
        # group faults
        grouped = {}
        for _, k in r['faults']:
            grouped[k] = grouped.get(k, 0) + 1
        if grouped:
            lines.append('')
            lines.append('Faults and how to fix them:')
            for k, n in sorted(grouped.items(), key=lambda kv: -{'minor': 1, 'serious': 2, 'dangerous': 3}[FAULTS[kv[0]][0]]):
                sev, text, tip = FAULTS[k]
                lines.append(f'  [{sev}] {text}  x{n}')
                lines.append(f'      tip: {tip}')
        else:
            lines.append('No faults. Excellent driving!')
        self.ui.append(Text(parent=camera.ui, text='\n'.join(lines[:26]), position=(-0.6, 0.29), origin=(-0.5, 0.5),
                            scale=0.92, wordwrap=95, z=-1.1))
        buttons = [('Retry', lambda: self.start_lesson(self.lesson_index))]
        if self.lesson_index + 1 < len(LESSONS):
            buttons.append(('Next lesson', lambda: self.start_lesson(self.lesson_index + 1)))
        buttons.append(('Menu', self.show_menu))
        for i, (label, fn) in enumerate(buttons):
            b = Button(parent=camera.ui, text=label, position=(-0.25 + i * 0.25, -0.38), scale=(0.22, 0.06), z=-1.1,
                       color=color.rgb(0.2, 0.28, 0.4))
            b.on_click = fn
            self.ui.append(b)

    def run(self):
        self.app.run()


def main():
    Simulator().run()
