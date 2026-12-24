#!/usr/bin/env python3
"""Study a video by measurement, then rebuild it as an editable After Effects comp.

  v2ae.py start VIDEO -o blueprint.json            probe, find cuts, begin a blueprint
  v2ae.py sheet VIDEO --from S --to S -o sheet.png consecutive frames, in reading order
  v2ae.py track VIDEO --roi x,y,w,h --from S --to S [--into blueprint.json --name N --type box]
                                                   measure one move and fit its ease curve
  v2ae.py jsx blueprint.json -o build.jsx          write the After Effects script

Needs ffmpeg, ffprobe and numpy. Everything runs locally.
"""
import argparse
import json
import math
import os
import subprocess
import sys
from fractions import Fraction

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode:
        sys.exit(cmd[0] + " failed: " + p.stderr.decode(errors="replace")[-800:])
    return p.stdout


def probe(path):
    j = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate,avg_frame_rate,start_time,nb_frames:format=duration",
                        "-of", "json", path]))
    if not j.get("streams"):
        sys.exit("no video stream in " + path)
    s = j["streams"][0]
    avg, real = Fraction(s["avg_frame_rate"]), Fraction(s["r_frame_rate"])
    return {"width": s["width"], "height": s["height"], "fps": avg or real, "duration": float(j["format"]["duration"]),
            "vfr": bool(avg) and abs(float(avg - real)) > 0.02}


def frames(path, fps, size, first=0, count=None, crop=None):
    """Decode frames [first, first + count) as RGB. Counting frames avoids seek rounding."""
    vf = ["trim=start_frame=%d%s" % (first, ":end_frame=%d" % (first + count) if count else "")]
    if crop:
        vf.append("crop=%d:%d:%d:%d:exact=1" % (crop[2], crop[3], crop[0], crop[1]))
        size = (crop[2], crop[3])
    else:
        vf.append("scale=%d:%d:flags=area" % size)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-vf", ",".join(vf),
           "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    n = size[0] * size[1] * 3
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        yield np.frombuffer(b, np.uint8).reshape(size[1], size[0], 3)
    p.stdout.close()
    if p.wait():
        sys.exit("ffmpeg failed while reading " + path)


def find_cuts(path, fps):
    prev, d = None, []
    for f in frames(path, fps, (64, 36)):
        f = f.astype(np.int16)
        d.append(0.0 if prev is None else float(np.abs(f - prev).mean()))
        prev = f
    d = np.array(d)
    cuts = []
    for i in range(1, d.size):
        near = np.r_[d[max(1, i - 6):i], d[i + 1:i + 7]]
        usual = float(np.median(near)) if near.size else 0.0
        if d[i] > max(8.0, 3.5 * usual) and d[i] >= near.max(initial=0) * 0.9:
            cuts.append(i)
    return cuts, d.size


# --- ease fitting -----------------------------------------------------------------------------------------------

S = np.linspace(0, 1, 401)


def bezier(e, x):
    x1, y1, x2, y2 = e
    a, b, c = 3 * (1 - S) ** 2 * S, 3 * (1 - S) * S ** 2, S ** 3
    return np.interp(x, a * x1 + b * x2 + c, a * y1 + b * y2 + c)


def fit_ease(t, p):
    """Fit cubic-bezier(x1,y1,x2,y2) plus the exact start and end time to measured progress p at times t."""
    dt = t[1] - t[0]
    moving = np.where((p > 0.004) & (p < 0.996))[0]
    a = t[max(0, moving[0] - 1)] if moving.size else t[0]
    b = t[min(t.size - 1, moving[-1] + 1)] if moving.size else t[-1]

    def err(v):
        t0, t1 = v[4], v[5]
        if t1 - t0 < dt * 0.5:
            return 9.0
        return float(np.sqrt(np.mean((bezier(v[:4], np.clip((t - t0) / (t1 - t0), 0, 1)) - p) ** 2)))
    starts = [(.33, .33, .67, .67), (.42, 0, .58, 1), (.16, 1, .3, 1), (.7, 0, .84, 0), (.25, .1, .25, 1),
              (.76, 0, .24, 1), (.05, .7, .1, 1), (.6, .04, .98, .34)]
    best, be = None, 9.0
    lo = np.array([0, 0, 0, 0, a - 3 * dt, b - 6 * dt])
    hi = np.array([1, 1, 1, 1, a + 3 * dt, b + 12 * dt])
    rng = np.random.default_rng(0)
    scored = sorted((err(np.array(s + (a, b))), s) for s in starts)[:4]
    for _, s in scored:
        v = np.array(s + (a, b), float)
        e = err(v)
        step = np.array([.2, .2, .2, .2, dt, dt])
        for _ in range(4000):
            w = np.clip(v + rng.normal(size=6) * step * (rng.random(6) < 0.5), lo, hi)
            q = err(w)
            if q < e:
                v, e, step = w, q, step * 1.15
            else:
                step = step * 0.995
            if step[0] < 1e-5:
                break
        if e < be:
            best, be = v, e
    return best, be


# --- tracking ----------------------------------------------------------------------------------------------------

def measure(path, info, roi, first, count, threshold):
    """Centre, spread and strength of whatever differs from the background inside the box, per frame."""
    rows = []
    x0, y0, w, h = roi
    X, Y = np.arange(w) + 0.5, np.arange(h) + 0.5
    for f in frames(path, info["fps"], None, first, count, roi):
        g = f.astype(np.float32)
        edge = np.concatenate([g[0], g[-1], g[:, 0], g[:, -1]])
        d = np.abs(g - np.median(edge, axis=0)).max(2)
        d[d < threshold] = 0
        total = float(d.sum())
        if total < threshold * 6:
            rows.append(None)
            continue
        px, py = d.sum(0) / total, d.sum(1) / total
        cx, cy = float(px @ X), float(py @ Y)
        cols, lines = np.where(d.any(0))[0], np.where(d.any(1))[0]
        rows.append({"cx": x0 + cx, "cy": y0 + cy,
                     "sx": math.sqrt(max(1e-6, float(px @ (X - cx) ** 2))),
                     "sy": math.sqrt(max(1e-6, float(py @ (Y - cy) ** 2))),
                     "sum": total, "color": f[d > d.max() * 0.8].mean(0),
                     "box": (x0 + int(cols[0]), y0 + int(lines[0]), int(cols[-1] - cols[0]) + 1, int(lines[-1] - lines[0]) + 1),
                     "clipped": bool(cols[0] == 0 or lines[0] == 0 or cols[-1] == w - 1 or lines[-1] == h - 1)})
    return rows


def moves(rows, t, end_ref):
    """Turn raw rows into named tracks relative to the settled (end) or departing (start) frame."""
    ref = rows[-1] if end_ref else rows[0]
    area = np.array([r["sx"] * r["sy"] for r in rows])
    return {"position": np.array([[r["cx"], r["cy"]] for r in rows]),
            "scale": np.array([[100 * r["sx"] / ref["sx"], 100 * r["sy"] / ref["sy"]] for r in rows]),
            "opacity": np.array([[100 * r["sum"] / a for r, a in zip(rows, area)]]).T
            / (max(r["sum"] / a for r, a in zip(rows, area)) or 1)}


QUIET = {"position": 1.5, "scale": 1.5, "opacity": 4.0}


def track(o):
    info = probe(o.video)
    fps = float(info["fps"])
    roi = [int(v) for v in o.roi.split(",")]
    if len(roi) != 4 or roi[2] < 4 or roi[3] < 4:
        sys.exit("--roi is x,y,w,h in pixels")
    first = int(round(o.start * fps))
    count = int(round(o.end * fps)) - first + 1
    if count < 3:
        sys.exit("a move needs at least 3 frames")
    raw = measure(o.video, info, roi, first, count, o.threshold)
    seen = [i for i, r in enumerate(raw) if r]
    if len(seen) < 3:
        sys.exit("nothing stands out from the background in that box. Try a lower --threshold or another box.")
    rows, idx = [raw[i] for i in seen], np.array(seen)
    if any(r["clipped"] for r in rows):
        print("warning: the element touches the edge of the box in some frames, so the numbers are off. Use a larger box.")
    t = (first + idx) / fps
    grow = rows[-1]["sum"] >= rows[0]["sum"] * 0.98
    keys, report = {}, []
    for name, v in moves(rows, t, grow).items():
        a, b = v[0], v[-1]
        dist = float(np.linalg.norm(b - a))
        travel = float(np.linalg.norm(v - a, axis=1).max())
        if travel < QUIET[name]:
            keys[name] = [{"t": float(t[0]), "v": [round(float(x), 2) for x in b]}]
            continue
        if dist < travel * 0.6:
            report.append("%-9s goes out and comes back: split the range at the turn and track each part" % name)
            continue
        p = (v - a) @ (b - a) / dist ** 2
        fit, err = fit_ease(t, p)
        e = [round(float(x), 3) for x in fit[:4]]
        A, B = [round(float(x), 2) for x in a], [round(float(x), 2) for x in b]
        keys[name] = [{"t": round(float(fit[4]), 4), "v": A, "ease": e}, {"t": round(float(fit[5]), 4), "v": B}]
        report.append("%-9s %s -> %s  %.3f-%.3f s (%.1f frames)  cubic-bezier(%s)  error %.1f%%%s" % (
            name, A, B, fit[4], fit[5], (fit[5] - fit[4]) * fps, ", ".join("%g" % x for x in e), err * 100,
            "  <- poor fit: probably two moves, split the range" if err > 0.03 else ""))
    print("frames %d-%d (%.3f-%.3f s)%s" % (first, first + count - 1, t[0], t[-1],
                                            "" if len(seen) == count else ", element visible in %d of %d" % (len(seen), count)))
    print("\n".join(report) if report else "nothing moves in that range")
    ref = rows[-1] if grow else rows[0]
    if o.into:
        with open(o.into) as f:
            bp = json.load(f)
        layer = {"name": o.name or "element %d" % (len(bp["layers"]) + 1), "type": o.type,
                 "start": round(float(t[0]), 4), "end": round(o.until or bp["comp"]["duration"], 4),
                 "w": ref["box"][2], "h": ref["box"][3],
                 "color": [round(float(c) / 255, 3) for c in ref["color"]], "keys": keys}
        if o.type == "text":
            layer.update(text=o.text or layer["name"], font=o.font, size=o.size or round(ref["box"][3] * 1.35))
        if o.type == "image":
            layer["file"] = os.path.abspath(o.file) if o.file else ""
        same = [i for i, x in enumerate(bp["layers"]) if x["name"] == layer["name"]]
        if same:
            old = bp["layers"][same[0]]
            for k, v in keys.items():                      # a second move on the same element extends it
                if len(v) > 1:
                    have = [q for q in old["keys"].get(k, []) if q["t"] < v[0]["t"] - 1e-4]
                    if len(old["keys"].get(k, [])) == 1:
                        have = []
                    old["keys"][k] = have + v
            print("extended layer '%s'" % layer["name"])
        else:
            bp["layers"].append(layer)
            print("added layer '%s'" % layer["name"])
        with open(o.into, "w") as f:
            json.dump(bp, f, indent=1)


def start(o):
    info = probe(o.video)
    fps = float(info["fps"])
    cuts, n = find_cuts(o.video, info["fps"])
    if info["vfr"]:
        print("warning: variable frame rate. Make a constant copy first, or frame times will drift:\n"
              "  ffmpeg -i IN -fps_mode cfr -r 30 -crf 12 OUT.mp4")
    bp = {"comp": {"name": os.path.splitext(os.path.basename(o.video))[0] + " rebuild", "width": info["width"],
                   "height": info["height"], "fps": round(fps, 5), "duration": round(n / fps, 5)},
          "reference": os.path.abspath(o.video), "cuts": [round(c / fps, 5) for c in cuts], "layers": []}
    with open(o.out, "w") as f:
        json.dump(bp, f, indent=1)
    print("%dx%d  %.3f fps  %d frames  %.2f s" % (info["width"], info["height"], fps, n, n / fps))
    print("%d cuts, %d shots" % (len(cuts), len(cuts) + 1))
    for i, (a, b) in enumerate(zip([0] + cuts, cuts + [n])):
        print("  shot %-3d %8.3f - %8.3f s  %4d frames" % (i + 1, a / fps, b / fps, b - a))


def sheet(o):
    info = probe(o.video)
    fps = float(info["fps"])
    first, last = int(round(o.start * fps)), int(round(o.end * fps))
    n = len(range(first, last + 1, o.every))
    if n > 120:
        sys.exit("%d frames is too many to read in one sheet. Use a shorter range or --every." % n)
    rows = math.ceil(n / o.cols)
    crop = ""
    if o.roi:
        x, y, w, h = [int(v) for v in o.roi.split(",")]
        crop = "crop=%d:%d:%d:%d," % (w, h, x, y)
    vf = ("trim=start_frame=%d:end_frame=%d,select='not(mod(n\\,%d))',%sscale=%d:-2,tile=%dx%d:padding=6:margin=6:color=white"
          % (first, last + 1, o.every, crop, o.width, o.cols, rows))
    run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", o.video, "-vf", vf, "-fps_mode", "passthrough",
         "-frames:v", "1", "-update", "1", o.out])
    print("%s: %d frames, %d per row, left to right" % (o.out, n, o.cols))
    for r in range(rows):
        a = first + r * o.cols * o.every
        b = min(last, a + (o.cols - 1) * o.every)
        print("  row %-2d %.3f - %.3f s" % (r + 1, a / fps, b / fps))


def jsx(o):
    with open(o.blueprint) as f:
        bp = json.load(f)
    for L in bp["layers"]:
        if L["type"] not in ("box", "ellipse", "text", "image", "null"):
            sys.exit("layer '%s': unknown type %s" % (L["name"], L["type"]))
        if L["type"] == "image" and not os.path.isfile(L.get("file", "")):
            sys.exit("layer '%s': image file not found: %s" % (L["name"], L.get("file")))
    with open(os.path.join(HERE, "build_template.jsx")) as f:
        body = f.read()
    data = json.dumps(bp, ensure_ascii=True, indent=1)     # ASCII only, so ExtendScript reads any encoding
    with open(o.out, "w") as f:
        f.write(body.replace("/*BLUEPRINT*/null", data, 1))
    print("%s: %d layers, %d cut markers. In After Effects: File > Scripts > Run Script File" % (
        o.out, len(bp["layers"]), len(bp["cuts"])))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    p.add_argument("video")
    p.add_argument("-o", "--out", default="blueprint.json")
    p.set_defaults(fn=start)
    p = sub.add_parser("sheet")
    p.add_argument("video")
    p.add_argument("--from", dest="start", type=float, required=True)
    p.add_argument("--to", dest="end", type=float, required=True)
    p.add_argument("--every", type=int, default=1)
    p.add_argument("--cols", type=int, default=6)
    p.add_argument("--width", type=int, default=320)
    p.add_argument("--roi")
    p.add_argument("-o", "--out", default="sheet.png")
    p.set_defaults(fn=sheet)
    p = sub.add_parser("track")
    p.add_argument("video")
    p.add_argument("--roi", required=True)
    p.add_argument("--from", dest="start", type=float, required=True)
    p.add_argument("--to", dest="end", type=float, required=True)
    p.add_argument("--threshold", type=float, default=24, help="0-255 difference from the background that counts")
    p.add_argument("--into")
    p.add_argument("--name")
    p.add_argument("--type", default="box", choices=["box", "ellipse", "text", "image", "null"])
    p.add_argument("--until", type=float, help="when the layer ends (default: end of the comp)")
    p.add_argument("--text")
    p.add_argument("--font", help="PostScript name, e.g. Inter-Bold")
    p.add_argument("--size", type=float)
    p.add_argument("--file")
    p.set_defaults(fn=track)
    p = sub.add_parser("jsx")
    p.add_argument("blueprint")
    p.add_argument("-o", "--out", default="build.jsx")
    p.set_defaults(fn=jsx)
    o = ap.parse_args()
    o.fn(o)


if __name__ == "__main__":
    main()
