"""Bounded microphone windows and a timestamped, revisable dictation draft."""
from collections import deque
import queue
import re
import time

import numpy as np


def windows(rate, seconds, interval, pending):
    """Called on the capture thread. Only the newest pending window matters."""
    limit = round(rate * seconds)
    stride = round(rate * interval)
    frames = deque()
    size = total = 0
    due = stride

    def capture(chunk):
        nonlocal size, total, due
        frame = np.asarray(chunk, dtype=np.float32).reshape(-1).copy()
        if not frame.size:
            return
        frames.append(frame)
        total += frame.size
        size += frame.size
        while size > limit:
            trim = min(size - limit, frames[0].size)
            if trim == frames[0].size:
                frames.popleft()
            else:
                frames[0] = frames[0][trim:]
            size -= trim
        if total >= due:
            due = (total // stride + 1) * stride
            try:
                pending.get_nowait()
            except queue.Empty:
                pass
            pending.put_nowait(((total - size) / rate, tuple(frames)))

    return capture


def merge(previous, offset, duration, words):
    """Join at a shared word near the left edge, keeping prior words before it."""
    fresh = []
    for item in words:
        word = item['word'].strip()
        start, end = float(item['start']), float(item['end'])
        if not (word and 0 <= start <= end <= duration + 1):
            return previous
        fresh.append((offset + (start + end) / 2, word))
    if not fresh or not previous:
        return fresh or previous
    # A truncated response must not wipe the most recent good speech.
    if fresh[-1][0] < previous[-1][0] - 1:
        return previous

    def key(word):
        return re.sub(r'[^\w]', '', word.casefold())

    cut = len(previous)
    while cut and previous[cut - 1][0] >= offset:
        cut -= 1
    # Reject a mostly missing overlap, e.g. a silence hallucination after
    # sustained speech. A later healthy result can still join the old draft.
    if len(previous) - cut >= 8 and len(fresh) * 2 < len(previous) - cut:
        return previous
    if offset == 0:
        return fresh
    if cut == len(previous):
        return previous + fresh
    # The first word can be clipped mid-syllable. Prefer a nearby intact
    # anchor, allowing small timestamp shifts and punctuation revisions.
    for j, (stamp, word) in enumerate(fresh[:10]):
        matches = [(abs(t - stamp), i) for i, (t, old) in
                   enumerate(previous[max(0, cut - 5):], max(0, cut - 5))
                   if abs(t - stamp) < 0.65 and key(old) == key(word) and key(word)]
        if matches:
            return previous[:min(matches)[1]] + fresh[j:]
    return previous[:cut] + fresh


def run(pending, stop, rate, interval, transcribe, publish):
    draft = []
    next_start = 0
    while not stop.wait(max(0, next_start - time.monotonic())):
        try:
            offset, frames = pending.get(timeout=0.2)
        except queue.Empty:
            continue
        if stop.is_set():
            break
        next_start = time.monotonic() + interval
        try:
            audio = np.concatenate(frames)
            words = transcribe(audio, rate, timed=True)
            if stop.is_set() or not words:
                continue
            updated = merge(draft, offset, len(audio) / rate, words)
            if updated is draft:
                continue
            draft = updated
            publish(' '.join(word for _, word in draft))
        except Exception as exc:
            print(f'[PREVIEW] Retaining previous draft: {exc}', flush=True)
