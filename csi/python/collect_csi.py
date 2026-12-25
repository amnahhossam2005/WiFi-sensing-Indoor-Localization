import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import serial

BAUD = 921600
COLUMNS = ("type,id,mac,rssi,rate,sig_mode,mcs,bandwidth,smoothing,not_sounding,aggregation,"
           "stbc,fec_coding,sgi,noise_floor,ampdu_cnt,channel,secondary_channel,"
           "local_timestamp,ant,sig_len,rx_format,len,first_word,data").split(",")

label = sys.argv[1] if len(sys.argv) > 1 else "test"
seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 30
port_name = sys.argv[3] if len(sys.argv) > 3 else "COM6"

out_dir = Path(__file__).parent / (sys.argv[4] if len(sys.argv) > 4 else "data")
out_dir.mkdir(exist_ok=True)
out_path = out_dir / f"{label}_{datetime.now():%Y%m%d_%H%M%S}.csv"

for left in range(10, 0, -1):
    print(f"Starting in {left} ...")
    time.sleep(1)

port = serial.Serial()
port.port, port.baudrate, port.timeout = port_name, BAUD, 1
port.dtr = port.rts = False
port.open()
port.rts = True
time.sleep(0.1)
port.reset_input_buffer()
port.rts = False

count = bad = send_errors = 0
start = None
opened = time.time()
print(f"Waiting for CSI on {port_name} ...")

with port, out_path.open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["pc_time", "label"] + COLUMNS)
    try:
        while start is None or time.time() - start < seconds:
            line = port.readline().decode("utf-8", errors="ignore").strip()
            if start is None and time.time() - opened > 30:
                print("No CSI for 30 s. Press the EN button, or check the Wi-Fi settings.")
                break
            if "ping_sock: send error" in line:
                send_errors += 1
                if send_errors == 1:
                    print("  [board] ping send errors started (counting them)")
            if not line.startswith("CSI_DATA"):
                if "ping_sock" not in line and line.startswith(("I (", "W (", "E (", "rst:")) and (
                        start is not None or any(k in line for k in ("wifi:", "connect", "got ip", "rst:"))):
                    print("  [board]", line)
                continue
            row = next(csv.reader([line]))
            try:
                values = json.loads(row[-1])
            except (ValueError, IndexError):
                values = None
            if (len(row) != len(COLUMNS) or not isinstance(values, list)
                    or str(len(values)) != row[-3]):
                bad += 1
                continue
            if start is None:
                start = time.time()
                print(f"Recording '{label}' for {seconds:.0f} s ...")
            writer.writerow([f"{time.time():.4f}", label] + row)
            count += 1
            if count % 100 == 0:
                print(f"  {count} readings")
    except KeyboardInterrupt:
        print("Stopped.")

print(f"Saved {count} readings ({bad} bad lines skipped, {send_errors} ping send errors) to {out_path}")
