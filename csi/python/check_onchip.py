import csv
import json
import sys

import serial

from csi_features import amplitude, features

port = serial.Serial()
port.port, port.baudrate, port.timeout = sys.argv[1] if len(sys.argv) > 1 else "COM11", 921600, 1
port.dtr = port.rts = False
port.open()
port.set_buffer_size(rx_size=1 << 20)
port.rts = True
port.rts = False

rows = {}
print(f"Waiting for {port.port} ...")
try:
    while True:
        line = port.readline().decode("utf-8", errors="ignore").strip()
        if line.startswith("CSI_DATA"):
            row = next(csv.reader([line]))
            try:
                values = json.loads(row[-1])
                if len(values) == 128:
                    rows[int(row[1])] = values
            except (ValueError, IndexError):
                pass
        elif line.startswith("CHG,"):
            try:
                _, first, last, n, chip, rssi = line.split(",")
                first, last, n, chip = int(first), int(last), int(n), float(chip)
            except ValueError:
                continue
            window = [rows[i] for i in range(first, last + 1) if i in rows]
            rows = {i: v for i, v in rows.items() if i >= first}
            if len(window) != n:
                print(f"skipped: chip used {n} readings, laptop received {len(window)}")
                continue
            laptop = features(amplitude(window))[0]
            print(f"readings {n:4}  rssi {rssi:>4}  chip {chip:.4f}  laptop {laptop:.4f}  difference {abs(chip - laptop):.4f}")
        elif "got ip" in line or line.startswith(("E (", "W (")):
            print("  [board]", line)
except KeyboardInterrupt:
    print("Stopped.")
