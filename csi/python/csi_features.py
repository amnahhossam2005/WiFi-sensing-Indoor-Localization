import numpy as np


def amplitude(raw):
    raw = np.asarray(raw, dtype=float)
    amp = np.hypot(raw[:, 0::2], raw[:, 1::2])[:, 2:]
    amp = amp[:, amp.any(axis=0)]
    return amp / amp.mean(axis=1, keepdims=True)


def features(part):
    std = part.std(axis=0)
    diff = np.abs(np.diff(part, axis=0)).mean(axis=0)
    return [std.mean(), std.max(), np.median(std), diff.mean(), diff.max(),
            diff.mean() / (std.mean() + 1e-9)]
