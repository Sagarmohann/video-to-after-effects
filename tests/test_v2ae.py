"""Draws a video with a known move, measures it, rebuilds it and compares. Run: python tests/test_v2ae.py"""
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "skills", "video-to-after-effects", "scripts", "v2ae.py")
sys.path.insert(0, os.path.dirname(TOOL))
import v2ae  # noqa: E402

W, H, FPS, N = 1280, 720, 30, 90
EASE = (0.7, 0.1, 0.1, 1.0)


def x_at(t):
    return 190 + 900 * float(v2ae.bezier(EASE, np.clip((t - 0.5) / 0.8, 0, 1)))


def frame(i):
    t = i / FPS
    f = np.empty((H, W, 3), np.float32)
    f[:] = (18, 20, 28) if i < 60 else (225, 215, 200)
    if i < 60:                                             # antialiased 200 x 120 card
        c = x_at(t)
        cov = np.clip(np.minimum(np.arange(W) + 1 - (c - 100), (c + 100) - np.arange(W)), 0, 1)
        f[300:420] += cov[None, :, None] * (np.array([240, 90, 50]) - f[300:420])
    return np.clip(f, 0, 255).astype(np.uint8)


def tool(*a):
    return subprocess.run([sys.executable, TOOL, *map(str, a)], check=True, capture_output=True, text=True).stdout


with tempfile.TemporaryDirectory() as d:
    v, bp, js, png = (os.path.join(d, n) for n in ("in.mp4", "bp.json", "build.jsx", "sheet.png"))
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(FPS),
                          "-i", "-", "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", v], stdin=subprocess.PIPE)
    for i in range(N):
        p.stdin.write(frame(i).tobytes())
    p.stdin.close()
    assert p.wait() == 0
    print(tool("start", v, "-o", bp))
    assert json.load(open(bp))["cuts"] == [2.0]
    tool("sheet", v, "--from", 0.5, "--to", 1.3, "-o", png)
    assert os.path.getsize(png) > 1000
    print(tool("track", v, "--roi", "40,250,1200,220", "--from", 0.3, "--to", 1.6, "--into", bp, "--name", "card", "--until", 2))
    print(tool("track", v, "--roi", "40,250,1200,220", "--from", 1.4, "--to", 1.6, "--into", bp, "--name", "label", "--type", "text", "--text", "Caf\u00e9"))
    k = json.load(open(bp))["layers"][0]["keys"]["position"]
    assert abs(k[0]["v"][0] - 190) < 1.5 and abs(k[1]["v"][0] - 1090) < 1.5, k
    tool("jsx", bp, "-o", js)
    ts = [i / FPS for i in range(10, 45)]
    subprocess.run(["node", os.path.join(HERE, "check_jsx.js"), js, json.dumps(ts), json.dumps([x_at(t) for t in ts])], check=True)
