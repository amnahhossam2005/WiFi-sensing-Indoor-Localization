# WiFi CSI presence sensing (ESP32 + ESP32-S3)

A person changes the paths of a WiFi signal. The boards read the channel state information (CSI) of each packet, and the laptop turns it into a room state.

## Current status

| Question | Status |
|---|---|
| Is someone walking? | Works in our tests |
| Is someone sitting or standing still? | Unreliable; better near a receiver or on the transmitter-receiver line |
| Sitting or standing? | Not possible yet |
| Falls, number of people, position | Not implemented |

Tests so far used one receiver at a time. Several receivers together have not been tested on hardware.

## Contents

| Path | Purpose |
|---|---|
| `firmware/csi_send` | Transmitter (ESP32), sends ESP-NOW packets |
| `firmware/csi_recv` | Receiver (ESP32-S3), prints CSI over USB |
| `firmware/csi_onchip` | Receiver that uses a home router as the source and also computes the signal change on the chip |
| `python/live.py` | Live occupied / vacant for one receiver |
| `python/multi_live.py` | One decision from several receivers |
| `python/live_states.py` | Live test with sounds: walking, still, silent when empty (Windows) |
| `python/record_session.py` | Guided recording on several receivers |
| `python/collect_csi.py` | Record one labelled file |
| `python/check_onchip.py` | Compare the on-chip value with the laptop value |
| `python/plot_csi.py` | Plot recordings |

## Requirements

- ESP-IDF 5.5.6
- Python 3 with the packages in `python/requirements.txt`
- One ESP32 as transmitter, one to four ESP32-S3 as receivers, data USB cables

## Flash the boards

Open the ESP-IDF terminal. Replace `COMx` with the port of each board.

```
cd firmware/csi_send
idf.py set-target esp32
idf.py -p COMx flash
```

```
cd firmware/csi_recv
idf.py set-target esp32s3
idf.py -p COMx flash
```

For `csi_onchip`, set the Wi-Fi name and password first (2.4 GHz only):

```
cd firmware/csi_onchip
idf.py set-target esp32s3
idf.py menuconfig        # Example Connection Configuration
idf.py -p COMx flash
```

The password is saved in `sdkconfig`. Do not share or commit that file.

## Run

```
cd python
pip install -r requirements.txt

python live.py COM11
python multi_live.py --calibrate COM11 COM12
python multi_live.py COM11 COM12
python record_session.py COM11 COM12
python live_states.py COM11            # stop: create a file named stop.flag, or Ctrl+C
python collect_csi.py empty 60 COM11
python check_onchip.py COM11           # csi_onchip firmware only
```

Only one program can use a serial port at a time. Close the serial monitor first.

For calibration the room must really be empty and quiet.

## How the decision works

1. Each packet is divided by its mean amplitude.
2. Over a 2 s window, the standard deviation of each subcarrier is averaged into one number (the signal change).
3. The empty room gives a limit (1.15 times the median of the empty-room values).
4. A value that stays above the limit means someone is there.

`live_states.py` uses two levels: walking (a high change) and still (a small change above the empty room, or a drop in signal strength).

## Source and licence

The firmware is modified from [Espressif esp-csi](https://github.com/espressif/esp-csi) (Apache 2.0, see `firmware/LICENSE`). The licence headers are kept, and other comments were removed. `csi_onchip` adds the on-chip computation; `csi_recv` changes two receiver settings and the logging level.
