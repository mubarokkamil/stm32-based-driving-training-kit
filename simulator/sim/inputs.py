"""
Driver inputs: STM32 over USB serial, with a keyboard fallback.

Serial protocol (one ASCII line per sample, ~100 Hz, ends with \\n):

    S,<steer>,<throttle>,<brake>,<clutch>,<gear>,<buttons>

    steer     -1000 (full left lock) .. 0 (centre) .. 1000 (full right lock)
    throttle  0 (released) .. 1000 (floored)
    brake     0 .. 1000
    clutch    0 (released, engine connected) .. 1000 (floored, disconnected)
    gear      -1 = reverse, 0 = neutral, 1..5, 9 = no shifter fitted (use keyboard)
    buttons   bitmask: bit0 ignition (momentary), bit1 left indicator (level),
              bit2 right indicator (level), bit3 horn (momentary),
              bit4 handbrake (level, 1 = on), bit5 aux / seatbelt (level)

Example:  S,-125,430,0,1000,1,2
Any line that does not start with "S," is ignored (use "#" for debug text).
If no valid line arrives for 0.5 s the simulator falls back to the keyboard.
"""
import threading
import time

from . import config

try:
    import serial
    import serial.tools.list_ports
except ImportError:          # pyserial not installed: keyboard only
    serial = None

# USB vendor ids that are likely to be our controller
LIKELY_VIDS = {0x0483: 'STMicroelectronics (native USB)', 0x1A86: 'CH340',
               0x10C4: 'CP210x', 0x0403: 'FTDI', 0x2341: 'Arduino'}


class Controls:
    """What the driver is doing this frame (all normalised)."""
    def __init__(self):
        self.steer = 0.0        # -1..1
        self.throttle = 0.0     # 0..1
        self.brake = 0.0        # 0..1
        self.clutch = 0.0       # 0..1 (1 = floored)
        self.gear = None        # None = no shifter, else -1..5
        self.ignition = False
        self.left_ind = False
        self.right_ind = False
        self.horn = False
        self.handbrake = None   # None = not provided by hardware
        self.aux = False


def parse_line(line):
    """Parse one protocol line. Returns a dict or None if invalid."""
    line = line.strip()
    if not line.startswith('S,'):
        return None
    if '*' in line:                      # optional checksum, ignored
        line = line.split('*', 1)[0]
    parts = line.split(',')
    if len(parts) != 7:
        return None
    try:
        steer, thr, brk, clu, gear, btn = (int(float(p)) for p in parts[1:])
    except ValueError:
        return None
    clamp = lambda v, lo, hi: max(lo, min(hi, v))
    return {
        'steer': clamp(steer, -1000, 1000) / 1000.0,
        'throttle': clamp(thr, 0, 1000) / 1000.0,
        'brake': clamp(brk, 0, 1000) / 1000.0,
        'clutch': clamp(clu, 0, 1000) / 1000.0,
        'gear': None if gear == 9 else clamp(gear, -1, 5),
        'buttons': btn,
    }


def find_port():
    if serial is None:
        return None
    if config.SERIAL_PORT:
        return config.SERIAL_PORT
    for p in serial.tools.list_ports.comports():
        if p.vid in LIKELY_VIDS:
            return p.device
    return None


class SerialReader(threading.Thread):
    """Background thread that keeps the latest sample from the STM32."""
    def __init__(self):
        super().__init__(daemon=True)
        self.latest = None
        self.last_time = 0.0
        self.port_name = None
        self.status = 'no pyserial' if serial is None else 'searching'
        self.lines_ok = 0
        self.lines_bad = 0
        self._stop = False

    @property
    def connected(self):
        return self.latest is not None and time.time() - self.last_time < 0.5

    def run(self):
        if serial is None:
            return
        while not self._stop:
            port = find_port()
            if not port:
                self.status = 'no controller found'
                time.sleep(1.0)
                continue
            try:
                with serial.Serial(port, config.SERIAL_BAUD, timeout=0.2) as ser:
                    self.port_name = port
                    self.status = f'open {port}'
                    buf = b''
                    while not self._stop:
                        chunk = ser.read(ser.in_waiting or 1)
                        if not chunk:
                            continue
                        buf += chunk
                        while b'\n' in buf:
                            raw, buf = buf.split(b'\n', 1)
                            d = parse_line(raw.decode('ascii', 'ignore'))
                            if d is None:
                                self.lines_bad += 1
                                continue
                            self.latest = d
                            self.last_time = time.time()
                            self.lines_ok += 1
                        if len(buf) > 4096:
                            buf = b''
            except Exception as e:      # unplugged, permission denied, ...
                self.status = f'error: {e.__class__.__name__}'
                self.port_name = None
                time.sleep(1.0)

    def stop(self):
        self._stop = True


class KeyboardDriver:
    """
    Turns key presses into smooth pedal / wheel movement so the keyboard
    behaves a bit like real pedals.  `keys` is a callable(name) -> bool.
    """
    def __init__(self):
        self.steer = 0.0
        self.throttle = 0.0
        self.brake = 0.0
        self.clutch = 0.0

    def update(self, dt, keys):
        def approach(cur, target, up, down):
            if target > cur:
                return min(target, cur + up * dt)
            return max(target, cur - down * dt)

        left = keys('a') or keys('left arrow')
        right = keys('d') or keys('right arrow')
        target = (-1.0 if left else 0.0) + (1.0 if right else 0.0)
        rate = 1.4 if target != 0 else 2.2       # wheel self-centres
        self.steer = approach(self.steer, target, rate, rate)

        gas = keys('w') or keys('up arrow')
        self.throttle = approach(self.throttle, 1.0 if gas else 0.0, 1.0, 3.0)
        brk = keys('s') or keys('down arrow')
        self.brake = approach(self.brake, 1.0 if brk else 0.0, 2.0, 4.0)

        # Clutch: press = floor it quickly, release = comes up slowly so you
        # can find the biting point. Holding E keeps it at the bite point.
        if keys('left shift') or keys('q'):
            self.clutch = approach(self.clutch, 1.0, 5.0, 5.0)
        elif keys('e'):
            self.clutch = approach(self.clutch, 0.52, 0.6, 0.6)
        else:
            self.clutch = approach(self.clutch, 0.0, 0.0, config.KEYBOARD_CLUTCH_RELEASE_RATE)
