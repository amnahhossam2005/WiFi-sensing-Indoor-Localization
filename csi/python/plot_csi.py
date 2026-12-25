import csv
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

BIN_S = 0.05


def load(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    t = np.array([int(r["local_timestamp"]) for r in rows]) / 1e6
    raw = np.array([json.loads(r["data"]) for r in rows], dtype=float)
    amp = np.hypot(raw[:, 0::2], raw[:, 1::2])
    amp = amp[:, 2:]
    amp = amp[:, amp.any(axis=0)]
    return t - t[0], amp


files = sys.argv[1:]
if not files:
    sys.exit("Usage: python plot_csi.py FILE1.csv [FILE2.csv ...]")

fig, axes = plt.subplots(2, len(files), figsize=(7 * len(files), 7),
                         squeeze=False, sharey="row")
for col, path in enumerate(files):
    t, amp = load(path)
    norm = amp / amp.mean(axis=1, keepdims=True)

    idx = (t / BIN_S).astype(int)
    grid = np.full((idx.max() + 1, norm.shape[1]), np.nan)
    for i in np.unique(idx):
        grid[i] = norm[idx == i].mean(axis=0)
    times = np.arange(len(grid)) * BIN_S

    ax = axes[0, col]
    ax.pcolormesh(times, np.arange(grid.shape[1]), grid.T, shading="nearest", vmin=0, vmax=2)
    ax.set_title(f"{Path(path).stem}  ({len(t)} readings)")
    ax.set_ylabel("subcarrier")

    window = int(1 / BIN_S)
    change = np.full(len(grid), np.nan)
    for i in range(window, len(grid)):
        part = grid[i - window:i]
        part = part[~np.isnan(part[:, 0])]
        if len(part) >= window // 2:
            change[i] = part.std(axis=0).mean()
    ax = axes[1, col]
    ax.plot(times, change)
    ax.set_xlabel("seconds")
    ax.set_ylabel("change (std)")

plt.tight_layout()
plt.savefig("csi_plot.png", dpi=110)
print("Saved csi_plot.png")
plt.show()
