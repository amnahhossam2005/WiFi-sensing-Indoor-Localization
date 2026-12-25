import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np

PATH = Path(__file__).parent / "calibration.json"
DEFAULT = 0.023
FACTOR = 1.15
LEAVE_S = 20
SAMPLES = 300
TIMEOUT_S = 300
MAX_QUIET = 0.06


class Calibration:
    def __init__(self, path=PATH):
        self.path = path
        self.requested = False
        self.phase = None
        try:
            self.threshold = float(json.loads(path.read_text())["threshold"])
        except (OSError, ValueError, KeyError):
            self.threshold = DEFAULT

    def request(self):
        self.requested = True

    def update(self, now, change):
        if self.requested:
            self.requested = False
            self.phase, self.until, self.values = "leave", now + LEAVE_S, []
        if self.phase is None:
            return None, None
        if self.phase == "leave":
            if now < self.until:
                return {"phase": "leave", "left": math.ceil(self.until - now)}, None
            self.phase, self.until = "measure", now + TIMEOUT_S
        self.values.append(change)
        if len(self.values) >= SAMPLES:
            return None, self._finish()
        if now > self.until:
            self.phase = None
            return None, "calibration failed: not enough data from the sensor"
        return {"phase": "measure", "left": math.ceil((SAMPLES - len(self.values)) * 0.2)}, None

    def _finish(self):
        self.phase = None
        quiet = float(np.median(self.values))
        if quiet > MAX_QUIET or np.percentile(self.values, 75) > quiet * FACTOR:
            return "calibration failed: the room was not quiet · old limit kept"
        self.threshold = quiet * FACTOR
        self.path.write_text(json.dumps({"threshold": self.threshold, "quiet": quiet,
                                         "when": f"{datetime.now():%Y-%m-%d %H:%M}"}))
        return f"calibrated · quiet {quiet:.4f} · limit {self.threshold:.4f}"
