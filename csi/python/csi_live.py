import csv
import json
import time
from collections import deque
from pathlib import Path

import numpy as np
import serial

from calibration import DEFAULT, Calibration
from csi_features import amplitude, features

ROOT = Path(__file__).parent
WINDOW_S, MIN_READINGS = 2.0, 40
FRAME_S = 0.2
HISTORY_S, MIN_HISTORY_S = 6.0, 3.0
CONFIRM_S = 2.0
SILENCE_S, BOOT_S = 3, 20


def parse(line):
    if not line.startswith("CSI_DATA"):
        return None
    row = next(csv.reader([line]))
    if len(row) != 25 or row[-3] != "128":
        return None
    return parse_data(row[-1])


def parse_data(text):
    try:
        values = json.loads(text)
    except ValueError:
        return None
    return values if isinstance(values, list) and len(values) == 128 else None


class Detector:
    def __init__(self, calibration=None):
        self.calibration = calibration
        self.window = deque()
        self.history = deque()
        self.next_frame = 0.0
        self.occupied = None
        self.above_since = None

    def reset(self):
        self.window.clear()
        self.above_since = None
        self.next_frame = 0.0

    def add(self, now, values):
        self.window.append((now, values))

    def step(self, now):
        while self.window and now - self.window[0][0] > WINDOW_S:
            self.window.popleft()
        if now < self.next_frame or len(self.window) < MIN_READINGS:
            return None
        self.next_frame = now + FRAME_S
        amp = amplitude([v for _, v in self.window])
        change = float(features(amp)[0])
        self.history.append((now, change))
        while now - self.history[0][0] > HISTORY_S:
            self.history.popleft()
        progress, message = self.calibration.update(now, change) if self.calibration else (None, None)
        if progress or message:
            self.occupied, self.above_since = None, None
            self.history.clear()
            self.history.append((now, change))
        threshold = self.calibration.threshold if self.calibration else DEFAULT
        level = float(np.median([c for _, c in self.history]))
        ready = len(self.history) * FRAME_S >= MIN_HISTORY_S
        if ready:
            if level <= threshold:
                self.occupied, self.above_since = False, None
            else:
                self.above_since = now if self.above_since is None else self.above_since
                if now - self.above_since >= CONFIRM_S:
                    self.occupied = True
                ready = self.occupied is not None
        return {"type": "frame", "ready": ready,
                "occupied": bool(self.occupied),"level": level, "threshold": threshold,
                "calibrating": progress, "message": message,
                "change": change, "readings": len(self.window),
                "spectrum": [round(float(a), 3) for a in amp[-1]]}


def serial_events(port_name, calibration=None):
    detector = Detector(calibration or Calibration())
    port = serial.Serial()
    port.port, port.baudrate, port.timeout = port_name, 921600, 0.5
    port.dtr = port.rts = False
    port.open()
    port.set_buffer_size(rx_size=1 << 20)
    try:
        while True:
            port.rts = True
            time.sleep(0.1)
            port.reset_input_buffer()
            port.rts = False
            detector.reset()
            yield {"type": "status", "state": "restarting"}
            restarted, last_data = time.time(), None
            while True:
                values = parse(port.readline().decode("utf-8", errors="ignore").strip())
                now = time.time()
                if values:
                    detector.add(now, values)
                    last_data = now
                if (now - last_data > SILENCE_S) if last_data else (now - restarted > BOOT_S):
                    break
                result = detector.step(now)
                if result:
                    yield result
    finally:
        port.close()


def replay_events():
    vacant = sorted((ROOT / "data").glob("vacant_*.csv"))
    occupied = sorted((ROOT / "data").glob("occupied_*.csv"))
    paths = [p for pair in zip(vacant[::-1], occupied[::-1]) for p in pair]
    if not paths:
        raise FileNotFoundError("no vacant/occupied recordings in data/")
    while True:
        for path in paths:
            with open(path, newline="") as f:
                rows = list(csv.DictReader(f))
            detector = Detector()
            offset = time.time() - float(rows[0]["pc_time"])
            for row in rows:
                values = parse_data(row["data"])
                if not values:
                    continue
                when = float(row["pc_time"]) + offset
                time.sleep(max(0.0, when - time.time()))
                detector.add(when, values)
                result = detector.step(when)
                if result:
                    result["source"] = path.stem
                    yield result
