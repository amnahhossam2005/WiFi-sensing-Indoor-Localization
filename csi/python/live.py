import sys
import time

from csi_live import serial_events

shown = 0.0
try:
    for event in serial_events(sys.argv[1] if len(sys.argv) > 1 else "COM6"):
        if event["type"] == "status":
            print("... restarting the board, wait a few seconds")
        elif time.time() - shown >= 1:
            shown = time.time()
            state = "..." if not event["ready"] else "OCCUPIED" if event["occupied"] else "vacant"
            print(f"{time.strftime('%H:%M:%S')}  {state:8s}  level={event['level']:.4f} "
                  f"(limit {event['threshold']})  change={event['change']:.3f}  readings={event['readings']}")
except KeyboardInterrupt:
    print("Stopped.")
