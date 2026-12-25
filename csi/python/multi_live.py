import queue
import sys
import threading
import time

from calibration import Calibration
from csi_live import ROOT, WINDOW_S, serial_events

DEFAULT_PORTS = ["COM11", "COM12", "COM13"]
STALE_S = 5


def reader(port, calibration, events):
    while True:
        try:
            for event in serial_events(port, calibration):
                events.put((port, event))
        except Exception as error:
            events.put((port, {"type": "status", "state": "error", "message": str(error)}))
            time.sleep(3)


def decide(latest, now):
    texts, votes = {}, []
    for port, (when, frame) in latest.items():
        if frame is None or now - when > STALE_S:
            texts[port] = "no data"
        elif frame.get("calibrating"):
            texts[port] = f"calibrating: {frame['calibrating']['phase']} {frame['calibrating']['left']}s"
        elif not frame["ready"]:
            texts[port] = "measuring"
        else:
            votes.append(frame["occupied"])
            mark = "*" if frame["occupied"] else " "
            texts[port] = (f"{frame['level']:.3f}/{frame['threshold']:.3f}{mark} "
                           f"{frame['readings'] / WINDOW_S:3.0f}/s")
    if any(votes):
        return "PRESENT", texts
    return ("EMPTY" if votes else "UNKNOWN"), texts


def main():
    ports = [a for a in sys.argv[1:] if not a.startswith("--")] or DEFAULT_PORTS
    events = queue.Queue()
    latest = {port: (0.0, None) for port in ports}
    calibrations = {}
    for port in ports:
        calibration = Calibration(ROOT / f"calibration_{port}.json")
        if "--calibrate" in sys.argv:
            calibration.request()
        elif not calibration.path.exists():
            print(f"{port}: not calibrated yet, using the old default limit (run with --calibrate)")
        calibrations[port] = calibration
        threading.Thread(target=reader, args=(port, calibration, events), daemon=True).start()
    if "--calibrate" in sys.argv:
        print("Calibration: leave the room now and stay out for about 90 seconds.")

    print("columns: change/limit (* = above), readings per second")
    next_print = time.time() + 1
    while True:
        try:
            port, event = events.get(timeout=0.2)
            if event["type"] == "frame":
                latest[port] = (time.time(), event)
                if event.get("message"):
                    print(f"{port}: {event['message']}")
            elif event["state"] == "error":
                print(f"{port}: {event['message']}")
        except queue.Empty:
            pass
        now = time.time()
        if now >= next_print:
            next_print = now + 1
            decision, texts = decide(latest, now)
            if "--simple" in sys.argv:
                print({"PRESENT": 1, "EMPTY": 0, "UNKNOWN": "?"}[decision], flush=True)
            else:
                print(time.strftime("%H:%M:%S"), " | ".join(f"{p} {texts[p]}" for p in ports), "->", decision)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
