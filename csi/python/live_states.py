import csv
import json
import sys
import time
import winsound
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
import serial

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from csi_features import amplitude, features
from record_session import COLUMNS

STOP = ROOT / "stop.flag"
TUNES = {
    "start": [(700, 200), (700, 200)],
    "come_in": [(800, 180), (1000, 180), (1300, 180), (1700, 450)],
    "noisy": [(500, 150), (400, 150), (300, 400)],
    "WALKING": [(2400, 90), (2400, 90), (2400, 90)],
    "STILL": [(900, 450)],
}


def tune(name):
    for freq, ms in TUNES.get(name, []):
        winsound.Beep(freq, ms)


port_name = sys.argv[1]
leave_s, empty_s = (float(a) for a in (sys.argv[2:4] + ["60", "60"][len(sys.argv[2:4]):]))
STOP.unlink(missing_ok=True)

port = serial.Serial()
port.port, port.baudrate, port.timeout = port_name, 921600, 0.5
port.dtr = port.rts = False
port.open()
port.set_buffer_size(rx_size=1 << 20)
port.rts = True
time.sleep(0.1)
port.reset_input_buffer()
port.rts = False

(ROOT / "records").mkdir(exist_ok=True)
stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
raw = open(ROOT / "records" / f"live_{stamp}.csv", "w", newline="")
log = open(ROOT / "records" / f"live_{stamp}_states.csv", "w", newline="")
raw_w, log_w = csv.writer(raw), csv.writer(log)
raw_w.writerow(["pc_time", "label"] + COLUMNS)
log_w.writerow(["clock", "live_second", "change", "rssi", "state"])

window, changes, rssis, quiet, quiet_rssi = deque(), deque(maxlen=4), deque(maxlen=6), [], []
phase, mark, next_calc, next_tone, live_start = "leave", time.time(), 0.0, 0.0, None
tune("start")
print("LEAVE the room now.", flush=True)
try:
    while not STOP.exists():
        line = port.readline().decode("utf-8", errors="ignore").strip()
        now = time.time()
        if line.startswith("CSI_DATA"):
            row = next(csv.reader([line]))
            try:
                values = json.loads(row[-1])
            except (ValueError, IndexError):
                values = []
            if len(row) == len(COLUMNS) and len(values) == 128:
                raw_w.writerow([f"{now:.4f}", phase] + row)
                window.append((now, values, int(row[3])))
        while window and now - window[0][0] > 2:
            window.popleft()
        if phase == "leave" and now - mark >= leave_s:
            phase, mark, quiet, quiet_rssi = "empty", now, [], []
            tune("start")
            print("Measuring the EMPTY room ...", flush=True)
        if phase == "empty" and now - mark >= empty_s:
            level = float(np.median(quiet)) if quiet else 0.0
            if not quiet or np.percentile(quiet, 90) > 1.25 * level:
                print("Not quiet (something moved). Measuring again.", flush=True)
                phase, mark, quiet, quiet_rssi = "empty", now, [], []
                tune("noisy")
            else:
                base_rssi = float(np.median(quiet_rssi))
                still_limit, walk_limit = 1.15 * level, max(1.7 * level, 0.07)
                phase, live_start = "live", now
                print(f"empty {level:.4f} rssi {base_rssi:.0f}  still above {still_limit:.4f}  walking above {walk_limit:.4f}", flush=True)
                tune("come_in")
        if now < next_calc or len(window) < 40:
            continue
        next_calc = now + 1
        change = float(features(amplitude([v for _, v, _ in window]))[0])
        rssi = float(np.median([r for _, _, r in window]))
        if phase == "empty":
            quiet.append(change)
            quiet_rssi.append(rssi)
        elif phase == "live":
            changes.append(change)
            rssis.append(rssi)
            level, power = float(np.median(changes)), float(np.median(rssis))
            if level > walk_limit:
                state = "WALKING"
            elif level > still_limit or power <= base_rssi - 3:
                state = "STILL"
            else:
                state = "EMPTY"
            t = int(now - live_start)
            log_w.writerow([f"{datetime.now():%H:%M:%S}", t, f"{change:.4f}", f"{rssi:.0f}", state])
            log.flush()
            print(f"{t // 60:2}:{t % 60:02}  change {change:.4f}  rssi {rssi:.0f}  {state}", flush=True)
            if now >= next_tone and state != "EMPTY":
                tune(state)
                next_tone = now + 2
except KeyboardInterrupt:
    pass
raw.close()
log.close()
STOP.unlink(missing_ok=True)
print("Stopped.")
