import csv
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import serial

BAUD = 921600
COLUMNS = ("type,id,mac,rssi,rate,sig_mode,mcs,bandwidth,smoothing,not_sounding,aggregation,"
           "stbc,fec_coding,sgi,noise_floor,ampdu_cnt,channel,secondary_channel,"
           "local_timestamp,ant,sig_len,rx_format,len,first_word,data").split(",")

STEPS = [
    ("empty_start", 30, 60, "LEAVE the room and close the door. Stay out."),
    ("still_on_rx1", 20, 60, "Come in. SIT STILL on the line between TX and RX1 (the first port)."),
    ("still_on_rx2", 20, 60, "SIT STILL on the line between TX and RX2 (the second port)."),
    ("still_far", 20, 60, "SIT STILL far from both lines."),
    ("walking", 10, 60, "WALK around the whole room."),
    ("empty_end", 30, 60, "LEAVE the room and close the door. Stay out."),
]


def beep(times):
    try:
        import winsound
        for _ in range(times):
            winsound.Beep(1200, 300)
            time.sleep(0.1)
    except (ImportError, RuntimeError):
        print("\a", end="")


class Receiver(threading.Thread):

    def __init__(self, name):
        super().__init__(daemon=True)
        self.name = name
        self.port = serial.Serial()
        self.port.port, self.port.baudrate, self.port.timeout = name, BAUD, 0.5
        self.port.dtr = self.port.rts = False
        self.port.open()
        try:
            self.port.set_buffer_size(rx_size=1 << 20)
        except (AttributeError, serial.SerialException):
            pass
        self.port.rts = True
        time.sleep(0.1)
        self.port.reset_input_buffer()
        self.port.rts = False
        self.lock = threading.Lock()
        self.writer = self.label = self.error = None
        self.count = self.seen = 0

    def run(self):
        while True:
            try:
                line = self.port.readline().decode("utf-8", errors="ignore").strip()
            except serial.SerialException as error:
                self.error = str(error)
                return
            if not line.startswith("CSI_DATA"):
                continue
            row = next(csv.reader([line]))
            try:
                values = json.loads(row[-1])
            except (ValueError, IndexError):
                continue
            if len(row) != len(COLUMNS) or not isinstance(values, list) or len(values) != 128:
                continue
            self.seen += 1
            with self.lock:
                if self.writer:
                    self.writer.writerow([f"{time.time():.4f}", self.label] + row)
                    self.count += 1


def countdown(seconds, text):
    for left in range(seconds, 0, -1):
        print(f"\r  {text} {left:3} s ", end="", flush=True)
        time.sleep(1)
    print()


def main():
    ports = sys.argv[1:] or ["COM11", "COM12"]
    receivers = [Receiver(p) for p in ports]
    for r in receivers:
        r.start()

    print(f"Checking {', '.join(ports)} ...")
    time.sleep(8)
    for r in receivers:
        print(f"  {r.name}: {r.seen} readings")
    if any(r.seen == 0 or r.error for r in receivers):
        print("A board sends nothing. Check that the TX board is powered, then run again.")
        return

    folder = Path(__file__).parent / "records" / f"session_{datetime.now():%Y%m%d_%H%M%S}"
    folder.mkdir(parents=True)
    print(f"\nSaving to {folder}\nThe whole session takes about 9 minutes. Do not move the boards.")

    for number, (step, ready, seconds, text) in enumerate(STEPS, 1):
        print(f"\nSTEP {number}/{len(STEPS)}: {text}")
        beep(1)
        countdown(ready, "get ready")
        files = []
        for r in receivers:
            f = open(folder / f"{step}_{r.name}.csv", "w", newline="")
            files.append(f)
            writer = csv.writer(f)
            writer.writerow(["pc_time", "label"] + COLUMNS)
            with r.lock:
                r.writer, r.label, r.count = writer, step, 0
        beep(2)
        countdown(seconds, "RECORDING")
        for r, f in zip(receivers, files):
            with r.lock:
                r.writer = None
            f.close()
            warning = "   <-- TOO FEW, check this board" if r.count < 30 * seconds else ""
            print(f"  {r.name}: {r.count} readings ({r.count / seconds:.0f}/s){warning}")
        beep(3)

    print(f"\nDone. Send me the folder name: {folder.name}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
    except serial.SerialException as error:
        print(f"Cannot open a port: {error}\nClose any open monitor and check the port names.")
