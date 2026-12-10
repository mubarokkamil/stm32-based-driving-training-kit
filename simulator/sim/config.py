"""
Settings you may want to change. Edit this file, save, and restart.
"""

# ---- Road rules -----------------------------------------------------------
# True  = keep LEFT  (Bangladesh, India, UK, Japan, Australia, ...)
# False = keep RIGHT (USA, Europe, Middle East, ...)
DRIVE_ON_LEFT = True
TOWN_SPEED_LIMIT_KMH = 40

# ---- STM32 controller -----------------------------------------------------
# None = auto-detect (looks for STM32 / CH340 / CP210x / FTDI USB serial).
# Or set explicitly, e.g. 'COM5' on Windows or '/dev/ttyACM0' on Linux.
SERIAL_PORT = None
SERIAL_BAUD = 115200
USE_SERIAL = True

# Flip an axis if the hardware is wired the other way round.
INVERT_STEER = False
# Dead zones (fraction of full travel) so a resting pedal reads exactly 0.
PEDAL_DEADZONE = 0.03
STEER_DEADZONE = 0.01

# ---- Keyboard fallback ----------------------------------------------------
# How fast the clutch comes up after you let go of Shift (full travel per
# second). Lower = easier to find the biting point.
KEYBOARD_CLUTCH_RELEASE_RATE = 0.25

# ---- Easier driving -------------------------------------------------------
# Start-up values for the two switches on the main menu.
BEGINNER_MODE = False   # True = the car works the clutch for you (no stalling)
# EASY MODE: for a rig with only the 4 pots (steering, gas, brake, clutch).
# The engine is always running, the gearbox is automatic, the seatbelt is always on and the
# handbrake is always off. The clutch pot, buttons, joystick and gear inputs from the board are
# ignored, so floating pins can't trigger anything.
# Reverse: stop the car, hold the brake nearly fully down for a moment -> switches Drive <-> Reverse.
EASY_MODE = True
EASY_REVERSE_BRAKE = 0.85   # brake pedal position (0..1) that counts as 'held down hard'
EASY_REVERSE_HOLD_S = 1.5   # seconds to hold it while stopped
COACH = True            # big on-screen prompts + lit-up pedal / gear diagram

# ---- Display --------------------------------------------------------------
WINDOW_SIZE = (1280, 720)
FULLSCREEN = False
START_IN_COCKPIT_VIEW = False
ENGINE_SOUND = True
# Real-time shadows. Turn off on very slow computers.
SHADOWS = True
