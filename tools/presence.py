"""Anonymous presence from Reachy's camera: how many people are in view, and where. Never who.

A face detector misses masks and costumes, so this is a person detector: NanoDet-Plus-m 1.5x 416 (models/nanodet,
Apache-2.0, COCO class 0), on the CPU with onnxruntime. Frames come from GStreamer (MJPEG 1080p from the camera, JPEGs
dropped down to FPS before decoding, letterboxed to 416 x 416 BGR) and live only in a numpy buffer until the next one:
nothing is written, sent or kept, and the output is counts and positions, plus the colour of the nearest person's
clothes as one word (owner 2026-10-31: "¡Ey, tú!"), which live_talk says and never logs.

Prints one JSON line per change of the people in view (--every: per frame), for checks. With --watch it runs until
killed and prints {"present": bool}, with the head correction in degrees towards the nearest person (yaw, pitch) on
each frame that has one: live_talk reads that, as a separate process on the A55 cores, so a camera failure cannot touch
the conversation. A person is a box with score >= PRESENT_SCORE: the 2026-10-30 walk test
gave 0.7-0.83 for someone walking past at 1-2 m, while something static in the room flickered at 0.35-0.45
(docs/lab-notebook/m8-vision.md).

usage: presence.py [--seconds 30] [--fps 2] [--threads 2] [--every] [--watch]
"""

import argparse
import base64
import collections
import ctypes
import json
import select
import signal
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

import numpy as np
import onnxruntime

sys.path.insert(0, str(Path(__file__).resolve().parent))
import character  # noqa: E402

MODEL = Path(__file__).resolve().parents[1] / "models/nanodet/nanodet-plus-m-1.5x-416.onnx"
SIZE = 416
STRIDES = (8, 16, 32)
REG_MAX = 7
MEAN = np.array([103.53, 116.28, 123.675], np.float32)
STD = np.array([57.375, 57.12, 58.395], np.float32)
PERSON = 0
SCORE_MIN = 0.35
IOU_MAX = 0.6
PRESENT_SCORE = 0.5
HITS_NEEDED, HITS_WINDOW = 2, 4  # frames: one stray box does not make a visitor
GONE_S = 5.0  # nobody for this long: gone (someone turning away, or a head move, is not leaving)
PR_SET_PDEATHSIG = 1
# measured on the robot (docs/lab-notebook/m9-stage.md): 1 degree of head yaw moves the image 3 px right, 1 of pitch 4 px up
PX_PER_YAW_DEG, PX_PER_PITCH_DEG = 3.0, 4.0
COLOURS = ("black", "white", "grey", "brown", "pink", "red", "orange", "yellow", "green", "blue", "purple")
FACE = 0.1  # where the head is in a person's box, from its top
COLOUR_FRAMES, COLOUR_VOTES = 5, 3  # the same colour on 3 of the last 5 frames (2.5 s) before she says it
COLOUR_SHARE = 0.45  # of the chest pixels: a striped or busy costume has no colour to name
COLOUR_LIGHT_MIN = 40.0  # mean of the frame: darker than this, everything looks black
LIGHT_TARGET = 90.0  # a dark frame is lifted towards this mean: the detector learned on well-lit photos
STAGE = character.DIR / "stage.json"


def die_with_parent():  # a gst-launch left behind would keep the camera
    ctypes.CDLL(None).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)


def camera():
    for sysfs in sorted(Path("/sys/class/video4linux").glob("video*")):
        if "Reachy Mini Camera" in (sysfs / "name").read_text():
            return f"/dev/{sysfs.name}"
    return None


def brighten(frame, gain_max):
    """The dark doorway. The letterbox bars do not count; a frame already bright enough is left alone."""
    gain = min(gain_max, LIGHT_TARGET / max(float(frame[91:325].mean()), 1.0))
    return np.clip(frame.astype(np.float32) * gain, 0, 255).astype(np.uint8) if gain > 1.2 else frame


def softmax_project(x):
    x = np.exp(x.reshape(-1, REG_MAX + 1))
    return (x / x.sum(axis=1, keepdims=True) @ np.arange(REG_MAX + 1)).reshape(-1, 4)


def iou(box, boxes):
    x1, y1 = np.maximum(box[0], boxes[:, 0]), np.maximum(box[1], boxes[:, 1])
    x2, y2 = np.minimum(box[2], boxes[:, 2]), np.minimum(box[3], boxes[:, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area = (box[2] - box[0]) * (box[3] - box[1])
    return inter / (area + (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1]) - inter + 1e-9)


class Detector:
    def __init__(self, threads=2):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        self.session = onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        self.anchors = []
        for stride in STRIDES:
            xv, yv = np.meshgrid(np.arange(SIZE // stride) * stride, np.arange(SIZE // stride) * stride)
            self.anchors.append(np.column_stack((xv.ravel() + 0.5 * (stride - 1), yv.ravel() + 0.5 * (stride - 1))))

    def __call__(self, bgr):
        """People in a 416 x 416 BGR frame: [(x1, y1, x2, y2, score)] in pixels."""
        blob = ((bgr.astype(np.float32) - MEAN) / STD).transpose(2, 0, 1)[None]
        outs = self.session.run(None, {self.input: blob})
        boxes, scores = [], []
        for cls, reg, stride, anchors in zip(outs[:3], outs[3:], STRIDES, self.anchors):  # 3 class maps, then 3 box maps
            cls, reg = cls.reshape(-1, cls.shape[-1]), reg.reshape(-1, 4 * (REG_MAX + 1))
            keep = cls[:, PERSON] >= SCORE_MIN
            if keep.any():
                d = softmax_project(reg[keep]) * stride
                a = anchors[keep]
                boxes.append(np.column_stack((a[:, 0] - d[:, 0], a[:, 1] - d[:, 1], a[:, 0] + d[:, 2], a[:, 1] + d[:, 3])))
                scores.append(cls[keep, PERSON])
        if not boxes:
            return []
        boxes, scores = np.clip(np.concatenate(boxes), 0, SIZE), np.concatenate(scores)
        order, found = scores.argsort()[::-1], []
        while len(order):
            best, order = order[0], order[1:]
            found.append((*boxes[best].tolist(), float(scores[best])))
            order = order[iou(boxes[best], boxes[order]) <= IOU_MAX]
        return found


class Frames:
    """The newest letterboxed frame from the camera, one at a time."""

    def __init__(self, device, fps=2):
        self.size = SIZE * SIZE * 3
        self.proc = subprocess.Popen(
            ["gst-launch-1.0", "-q", "v4l2src", f"device={device}", "!", "image/jpeg,width=1920,height=1080", "!",
             "videorate", "drop-only=true", "!", f"image/jpeg,framerate={fps}/1", "!", "jpegdec", "!", "videoconvert",
             "!", "videoscale", "add-borders=true", "!", f"video/x-raw,format=BGR,width={SIZE},height={SIZE},"
             "pixel-aspect-ratio=1/1", "!", "fdsink", "fd=1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            preexec_fn=die_with_parent)

    def read(self):
        data = self.proc.stdout.read(self.size)
        if len(data) < self.size:
            return None
        return np.frombuffer(data, np.uint8).reshape(SIZE, SIZE, 3)

    def close(self):
        self.proc.terminate()
        self.proc.wait(timeout=5)


class Tracker:
    """present: someone in view, from boxes per frame."""

    def __init__(self):
        self.hits, self.last, self.present = [], None, False

    def update(self, people, now):
        hit = any(p[4] >= PRESENT_SCORE for p in people)
        self.hits = (self.hits + [hit])[-HITS_WINDOW:]
        if hit:
            self.last = now
        if not self.present and sum(self.hits) >= HITS_NEEDED:
            self.present = True
        elif self.present and now - self.last > GONE_S:
            self.present = False
        return self.present


def colour_of(bgr):
    """The main colour of some BGR pixels, as a word, or None if no colour wins. Per pixel, in hue, saturation and value."""
    p = bgr.reshape(-1, 3).astype(np.float32) / 255
    b, g, r = p.T
    v, c = p.max(1), p.max(1) - p.min(1)
    s, safe = c / np.maximum(v, 1e-6), np.maximum(c, 1e-6)
    h = 60 * np.where(v == r, ((g - b) / safe) % 6, np.where(v == g, (b - r) / safe + 2, (r - g) / safe + 4))
    grey = s < 0.2
    kinds = np.select(
        [v < 0.2, grey & (v > 0.7), grey & (v < 0.32), grey,
         (h >= 8) & (h < 45) & (v < 0.62),  # dark orange is what brown is
         (h >= 300) & (h < 345), ((h < 12) | (h >= 345)) & (s < 0.5) & (v > 0.6),
         (h < 12) | (h >= 345), h < 40, h < 70, h < 170, h < 260],
        [0, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9], 10)
    counts = np.bincount(kinds, minlength=11)
    return COLOURS[int(counts.argmax())] if counts.max() >= COLOUR_SHARE * len(kinds) else None


def clothes(frame, people):
    """Colour of the nearest person's chest: never who they are, only a word for this moment, not kept or logged.
    None in the dark, or when they are too far to tell."""
    near = [p for p in people if p[4] >= PRESENT_SCORE]
    if not near or float(frame[91:325].mean()) < COLOUR_LIGHT_MIN:
        return None
    x1, y1, x2, y2, _ = max(near, key=lambda p: p[3] - p[1])
    w, h = x2 - x1, y2 - y1
    top, bottom = max(int(y1 + 0.3 * h), 91), min(int(y1 + 0.55 * h), 325)
    left, right = int(x1 + 0.3 * w), int(x2 - 0.3 * w)
    if h < 60 or bottom - top < 6 or right - left < 6:
        return None
    return colour_of(frame[top:bottom, left:right])


def png(bgr):
    """A BGR frame as PNG bytes, by hand: only zlib here, and the frame stays in memory."""
    h, w, _ = bgr.shape
    raw = b"".join(b"\0" + bgr[y, :, ::-1].tobytes() for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


def towards(people):
    """Head correction in degrees to centre the nearest (tallest) person's head."""
    x1, y1, x2, y2, _ = max((p for p in people if p[4] >= PRESENT_SCORE), key=lambda p: p[3] - p[1])
    return {"yaw": round((SIZE / 2 - (x1 + x2) / 2) / PX_PER_YAW_DEG, 1),
            "pitch": round((y1 + FACE * (y2 - y1) - SIZE / 2) / PX_PER_PITCH_DEG, 1)}


def summary(people):
    """Anonymous: size and left-right position of each box (x from -1, the image's left and Reachy's left, to 1)."""
    return [{"x": round((p[0] + p[2]) / SIZE - 1, 2), "h": round((p[3] - p[1]) / SIZE, 2), "score": round(p[4], 2)}
            for p in people]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=float, default=30)
    p.add_argument("--fps", type=int, default=2)
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--every", action="store_true")
    p.add_argument("--watch", action="store_true")
    a = p.parse_args()
    device = camera()
    if device is None:
        sys.exit("no Reachy Mini camera")
    detect, frames = Detector(a.threads), Frames(device, a.fps)
    gain_max = json.loads(STAGE.read_text()).get("dark_gain_max", 1.0)
    t0, last, n, times, seen = time.monotonic(), None, 0, [], 0
    tracker, worn = Tracker(), collections.deque(maxlen=COLOUR_FRAMES)
    try:
        while a.watch or time.monotonic() - t0 < a.seconds:
            frame = frames.read()
            if frame is None:
                print(json.dumps({"event": "camera_ended"}), flush=True)
                break
            t1 = time.monotonic()
            people = detect(brighten(frame, gain_max))
            times.append(time.monotonic() - t1)
            if a.watch:
                n += 1
                if n % (a.fps * 60) == 0:  # the mean of a minute's light, for the dark doorway
                    # the box too: one that never moves for an hour is the room, not a visitor (anonymous: size and position)
                    print(json.dumps({"present": tracker.present, "light": round(float(frame[91:325].mean()), 1),
                                      "boxes": summary(people)[:3]}), flush=True)
                if select.select([sys.stdin], [], [], 0)[0] and sys.stdin.readline().strip() == "snap":
                    # "¿qué ves?": this frame, without the letterbox bars, to live_talk's memory and nowhere else
                    print(json.dumps({"present": tracker.present,
                                      "snap": base64.b64encode(png(brighten(frame, gain_max)[91:325])).decode()}), flush=True)
                state = tracker.update(people, t1)
                worn.append(clothes(frame, people))
                colour, votes = collections.Counter(worn).most_common(1)[0]
                colour = colour if colour and votes >= COLOUR_VOTES else None
                if changed := state != last:
                    last = state
                near = any(p[4] >= PRESENT_SCORE for p in people)
                if changed or (state and near):
                    count = sum(p[4] >= PRESENT_SCORE for p in people)
                    print(json.dumps({"present": state, "people": count, **(towards(people) if state and near else {}),
                                      **({"colour": colour} if colour else {})}), flush=True)
                continue
            n += 1
            seen += bool(people)
            if a.every or len(people) != last:
                print(json.dumps({"t": round(time.monotonic() - t0, 1), "people": len(people), "boxes": summary(people),
                                  "light": round(float(frame[:, :, 1].mean()), 1), "colour": clothes(frame, people)}),
                      flush=True)
                last = len(people)
    finally:
        frames.close()
    print(json.dumps({"frames": n, "fps": round(n / (time.monotonic() - t0), 2), "frames_with_people": seen,
                      "detect_ms_median": round(float(np.median(times)) * 1000) if times else None,
                      "detect_ms_max": round(max(times) * 1000) if times else None}), flush=True)


if __name__ == "__main__":
    main()
