"""
Check your STM32 controller without starting the simulator.

    python tools/serial_monitor.py            (auto-detect the port)
    python tools/serial_monitor.py COM5       (Windows)
    python tools/serial_monitor.py /dev/ttyACM0

It prints the parsed values ~10 times a second, with bar graphs, so you can
see each pedal, the steering and the gear lever move. Ctrl+C to quit.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sim import config            # noqa: E402
from sim.inputs import parse_line, find_port  # noqa: E402

try:
    import serial
except ImportError:
    sys.exit('pyserial is not installed:  pip install pyserial')


def bar(v, width=20, signed=False):
    if signed:
        mid = width // 2
        pos = int(round((v + 1) / 2 * width))
        return ''.join('|' if i == mid else ('#' if (mid <= i < pos or pos <= i < mid) else '.') for i in range(width))
    n = int(round(v * width))
    return '#' * n + '.' * (width - n)


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else find_port()
    if not port:
        import serial.tools.list_ports as lp
        print('No controller found. Serial ports on this computer:')
        for p in lp.comports():
            print(f'  {p.device:12s} {p.description}  vid={p.vid} pid={p.pid}')
        sys.exit('Give the port name as an argument, e.g.  python tools/serial_monitor.py COM5')
    print(f'Opening {port} ...')
    ok = bad = 0
    last_print = 0.0
    t0 = time.time()
    with serial.Serial(port, config.SERIAL_BAUD, timeout=0.5) as ser:
        while True:
            raw = ser.readline().decode('ascii', 'ignore').strip()
            if not raw:
                print('  (no data - is the firmware running?)')
                continue
            if raw.startswith('#'):
                print('  firmware says:', raw)
                continue
            d = parse_line(raw)
            if d is None:
                bad += 1
                continue
            ok += 1
            now = time.time()
            if now - last_print > 0.1:
                last_print = now
                rate = ok / max(0.001, now - t0)
                b = d['buttons']
                names = [n for bit, n in ((1, 'IGN'), (2, 'LEFT'), (4, 'RIGHT'), (8, 'HORN'), (16, 'HANDBRAKE'), (32, 'AUX')) if b & bit]
                g = d['gear']
                gs = 'none' if g is None else {-1: 'R', 0: 'N'}.get(g, str(g))
                print(f"steer {d['steer']:+.2f} [{bar(d['steer'], 21, True)}]  "
                      f"thr {bar(d['throttle'], 10)} brk {bar(d['brake'], 10)} clu {bar(d['clutch'], 10)}  "
                      f"gear {gs:4s} {' '.join(names):30s} {rate:5.0f} Hz  bad {bad}")


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
