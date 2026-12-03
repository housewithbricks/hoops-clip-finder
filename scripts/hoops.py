#!/usr/bin/env python3
"""hoops.py - find one player's plays in long basketball recordings.

Subcommands (run `hoops.py <cmd> -h` for flags):
  probe       size, duration, rotation and HDR transfer of a video
  pick-color  sample a jersey colour at a pixel and print an HSV range for it
  scan        decode a whole video at low fps; store jersey and ball blobs per frame
  candidates  rank moments where the ball is held above the jersey (shot signature)
  sheet       contact sheet of a time window (full frame or a crop), optional pixel grid
  cut         cut a clip to upright SDR H.264 1080x1920 (tone-maps iPhone HDR)
  track       follow the jersey through a cut clip; writes per-frame boxes (+ debug sheet)
  keys        build a track from hand-placed keyframes when auto tracking fails
  camkeys     turn a track into camera-follow + name-tag keyframes for a HyperFrames timeline

Coordinates are always pixels of the upright full-resolution frame (e.g. 1080x1920
for vertical phone video). Times are seconds in the file named on the command line.
"""
import argparse, json, math, os, shutil, subprocess, sys

try:
    import numpy as np
    import cv2
except ImportError:  # pragma: no cover
    sys.exit("needs numpy and opencv: pip install -r requirements.txt")

# OpenCV HSV: H 0-180, S 0-255, V 0-255. Lists of (lo, hi) ranges.
PRESETS = {
    "green":  [((40, 70, 60), (85, 255, 255))],
    "red":    [((0, 120, 70), (8, 255, 255)), ((170, 120, 70), (180, 255, 255))],
    "yellow": [((20, 110, 110), (34, 255, 255))],
    "blue":   [((95, 90, 50), (128, 255, 255))],      # clashes with blue gym walls/pads
    "purple": [((130, 60, 50), (158, 255, 255))],
    "pink":   [((158, 60, 110), (172, 255, 255))],
    "orange": [((9, 140, 120), (20, 255, 255))],      # clashes with the ball and wood floors
}
BALL = [((3, 120, 90), (18, 255, 255))]


# ---------------------------------------------------------------- video io
def ffprobe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,color_transfer,r_frame_rate:stream_side_data=rotation:format=duration",
         "-of", "json", path], capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    st = j["streams"][0]
    rot = 0
    for sd in st.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    w, h = st["width"], st["height"]
    upright = (h, w) if rot in (90, -90, 270, -270) else (w, h)
    return {"width": w, "height": h, "rotation": rot, "upright": upright,
            "transfer": st.get("color_transfer", ""), "duration": float(j["format"]["duration"]),
            "hdr": st.get("color_transfer", "") in ("smpte2084", "arib-std-b67")}


_FILTERS = None
def _has_filter(name):
    global _FILTERS
    if _FILTERS is None:
        _FILTERS = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return f" {name} " in _FILTERS


def _rot_filter(rot):
    return {-90: "transpose=clock", 270: "transpose=clock", 90: "transpose=cclock",
            -270: "transpose=cclock", 180: "hflip,vflip", -180: "hflip,vflip"}.get(rot, "")


def decode_args(path, out_w, start=None, dur=None, fps=None, info=None):
    """ffmpeg input args + -vf chain producing upright SDR frames `out_w` wide."""
    info = info or ffprobe(path)
    uw, uh = info["upright"]
    out_h = int(round(uh * out_w / uw / 2)) * 2
    rot = info["rotation"]
    # pre-rotation size for scalers that run before transpose
    sw, sh = (out_h, out_w) if rot in (90, -90, 270, -270) else (out_w, out_h)
    pre = ["-nostdin", "-v", "error", "-noautorotate"]
    chain = []
    if fps:
        chain.append(f"fps={fps}")
    if info["hdr"] and sys.platform == "darwin" and _has_filter("scale_vt"):
        pre += ["-hwaccel", "videotoolbox", "-hwaccel_output_format", "videotoolbox_vld"]
        chain += [f"scale_vt=w={sw}:h={sh}:color_matrix=bt709:color_primaries=bt709:color_transfer=bt709",
                  "hwdownload", "format=p010le", "format=yuv420p"]
    elif info["hdr"] and _has_filter("zscale") and _has_filter("tonemap"):
        chain += [f"zscale=w={sw}:h={sh}:t=linear:npl=100", "format=gbrpf32le", "zscale=p=bt709",
                  "tonemap=hable:desat=0", "zscale=t=bt709:m=bt709:r=tv", "format=yuv420p"]
    else:
        if info["hdr"]:
            print("warning: HDR source but no scale_vt/zscale; colours will be washed out", file=sys.stderr)
        chain.append(f"scale={sw}:{sh}")
    rf = _rot_filter(rot)
    if rf:
        chain.append(rf)
    seek = (["-ss", f"{start}"] if start is not None else []) + (["-t", f"{dur}"] if dur is not None else [])
    return pre + seek + ["-i", path], chain, (out_w, out_h)


def frames(path, out_w, start=None, dur=None, fps=None, info=None, max_frames=None):
    """Yield BGR uint8 frames (upright, SDR)."""
    inp, chain, (w, h) = decode_args(path, out_w, start, dur, fps, info)
    lim = ["-frames:v", str(max_frames)] if max_frames else []
    cmd = ["ffmpeg"] + inp + ["-an", "-vf", ",".join(chain + ["format=bgr24"])] + lim + ["-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n = w * h * 3
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally:
        if p.poll() is None:
            p.kill()  # caller stopped early; avoid ffmpeg broken-pipe noise
        p.stdout.close()
        p.wait()


def mask(hsv, ranges):
    m = None
    for lo, hi in ranges:
        r = cv2.inRange(hsv, tuple(lo), tuple(hi))
        m = r if m is None else cv2.bitwise_or(m, r)
    return m


def color_ranges(a):
    if a.hsv:
        return json.loads(a.hsv)
    if a.color not in PRESETS:
        sys.exit(f"unknown --color {a.color}; use one of {sorted(PRESETS)} or --hsv from pick-color")
    return PRESETS[a.color]


def add_color_args(p):
    p.add_argument("--color", default="green", help=f"jersey preset: {', '.join(PRESETS)}")
    p.add_argument("--hsv", help="JSON list of [[h,s,v],[h,s,v]] ranges (from pick-color); overrides --color")


def fmt_t(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


# ---------------------------------------------------------------- commands
def cmd_probe(a):
    for f in a.files:
        i = ffprobe(f)
        print(f"{f}: {i['width']}x{i['height']} rot={i['rotation']} upright={i['upright'][0]}x{i['upright'][1]} "
              f"dur={i['duration']:.2f}s ({fmt_t(i['duration'])}) transfer={i['transfer'] or 'n/a'} hdr={i['hdr']}")


def cmd_pick_color(a):
    info = ffprobe(a.src)
    W = info["upright"][0]
    f = next(frames(a.src, W, start=a.t, info=info, max_frames=1))
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    r = a.radius
    patch = hsv[max(0, a.y - r):a.y + r + 1, max(0, a.x - r):a.x + r + 1].reshape(-1, 3)
    h, s, v = [int(np.median(patch[:, i])) for i in range(3)]
    # shirts swing from shadow to direct light, so keep the top of S and V open
    lo = [max(0, h - a.dh), max(40, s - a.ds), max(40, v - a.dv)]
    hi = [min(180, h + a.dh), 255, 255]
    rng = [[lo, hi]]
    if h - a.dh < 0:
        rng = [[[0, lo[1], lo[2]], hi], [[180 + h - a.dh, lo[1], lo[2]], [180, 255, 255]]]
    print(f"median HSV at ({a.x},{a.y}) t={a.t}: {h},{s},{v}")
    if s < 60:
        print("warning: low saturation (white/grey/black kit) - colour tracking will be unreliable; "
              "plan on `keys` (hand-placed positions)", file=sys.stderr)
    print(json.dumps(rng))


def cmd_scan(a):
    info = ffprobe(a.src)
    ranges = color_ranges(a)
    W = a.width
    scale = info["upright"][0] / W
    rows, i = [], 0
    for f in frames(a.src, W, start=a.start, dur=a.dur, fps=a.fps, info=info):
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        g = cv2.morphologyEx(mask(hsv, ranges), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        k, _, st, _ = cv2.connectedComponentsWithStats(g)
        H = f.shape[0]
        jerseys = [[int(x), int(y), int(w), int(h), int(ar)] for x, y, w, h, ar in st[1:]
                   if ar >= 6 and y < H * 0.8]  # skip shoes/reflections low in frame
        o = mask(hsv, BALL)
        k2, _, st2, _ = cv2.connectedComponentsWithStats(o)
        balls = [[int(x), int(y), int(w), int(h), int(ar)] for x, y, w, h, ar in st2[1:]
                 if 2 <= ar <= 120 and max(w, h) <= 3 * min(w, h) + 2]
        rows.append([round((a.start or 0) + i / a.fps, 3), jerseys, balls])
        i += 1
    json.dump({"src": a.src, "fps": a.fps, "scale": scale, "width": W, "rows": rows}, open(a.out, "w"))
    print(f"{a.src}: {len(rows)} frames scanned -> {a.out}")


def cmd_candidates(a):
    d = json.load(open(a.scan))
    sc, rows = d["scale"], d["rows"]
    held = {}
    for t, jerseys, balls in rows:
        best = None
        for gx, gy, gw, gh, ga in jerseys:
            if ga < a.min_area:
                continue
            gcx = gx + gw / 2
            for bx, by, bw, bh, _ in balls:
                bcx, bcy = bx + bw / 2, by + bh / 2
                if gy - 1.6 * gh < bcy < gy + 0.2 * gh and abs(bcx - gcx) < 0.9 * gw + 3:
                    if best is None or ga > best[4]:
                        best = (gcx, gy, gw, gh, ga)
        if best:
            held[t] = best
    ev = []
    gap = 1.0 / d["fps"] * 3 + 1e-6
    for t in sorted(held):
        if ev and t - ev[-1][-1] <= gap:
            ev[-1].append(t)
        else:
            ev.append([t])
    out = []
    for e in ev:
        sizes = [held[t][3] for t in e]
        gcx, gy, gw, gh, ga = held[e[len(e) // 2]]
        score = len(e) * (1 + max(sizes) / 20)
        out.append({"start": e[0], "end": e[-1], "frames": len(e), "score": round(score, 1),
                    "x": round(gcx * sc), "shirt_top": round(gy * sc), "shirt_h": round(gh * sc)})
    out.sort(key=lambda r: -r["score"])
    out = out[:a.top]
    if a.near is not None:
        out.sort(key=lambda r: abs(r["start"] - a.near))
    for r in out:
        print(f"{fmt_t(r['start'])}  t={r['start']:<8} frames={r['frames']:<3} score={r['score']:<6} "
              f"x={r['x']} shirt_top={r['shirt_top']} shirt_h={r['shirt_h']}")
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)


def _tile(imgs, cols, pad=4):
    h, w = imgs[0].shape[:2]
    rows = []
    for i in range(0, len(imgs), cols):
        row = imgs[i:i + cols] + [np.zeros_like(imgs[0])] * (cols - len(imgs[i:i + cols]))
        rows.append(np.hstack([np.pad(x, ((pad, pad), (pad, pad), (0, 0))) for x in row]))
    return np.vstack(rows)


def _grid(img, x0, y0, sc, step=100):
    """draw full-frame pixel gridlines on a crop that starts at (x0,y0) and was scaled by sc."""
    h, w = img.shape[:2]
    for gx in range((x0 // step + 1) * step, x0 + int(w / sc), step):
        px = int((gx - x0) * sc)
        cv2.line(img, (px, 0), (px, h), (255, 255, 255), 1)
        cv2.putText(img, str(gx), (px + 2, 14), 0, 0.42, (0, 255, 255), 1)
    for gy in range((y0 // step + 1) * step, y0 + int(h / sc), step):
        py = int((gy - y0) * sc)
        cv2.line(img, (0, py), (w, py), (255, 255, 255), 1)
        cv2.putText(img, str(gy), (2, py - 3), 0, 0.42, (0, 255, 255), 1)


def cmd_sheet(a):
    info = ffprobe(a.src)
    UW, UH = info["upright"]
    x, y, w, h = [int(v) for v in a.crop.split(",")] if a.crop else (0, 0, UW, UH)
    dec_w = UW if a.crop else min(UW, 540)
    k = dec_w / UW
    imgs = []
    for i, f in enumerate(frames(a.src, dec_w, start=a.start, dur=a.dur, fps=a.fps, info=info)):
        c = f[int(y * k):int((y + h) * k), int(x * k):int((x + w) * k)]
        sc = a.tile / c.shape[1]
        c = cv2.resize(c, (a.tile, int(c.shape[0] * sc)))
        if a.grid:
            _grid(c, x, y, sc * k)
        t = a.start + i / a.fps
        cv2.putText(c, f"{t:.2f}", (6, c.shape[0] - 8), 0, 0.6, (0, 0, 0), 4)
        cv2.putText(c, f"{t:.2f}", (6, c.shape[0] - 8), 0, 0.6, (60, 60, 255), 2)
        imgs.append(c)
    if not imgs:
        sys.exit("no frames decoded (check --start/--dur)")
    cv2.imwrite(a.out, _tile(imgs, a.cols), [cv2.IMWRITE_JPEG_QUALITY, 85])
    print(f"{len(imgs)} frames -> {a.out}")


def cmd_cut(a):
    info = ffprobe(a.src)
    inp, chain, _ = decode_args(a.src, a.width, start=a.start, dur=a.dur, info=info)
    tmp = a.out + ".tmp.mp4"
    cmd = ["ffmpeg", "-y"] + inp + ["-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
           "-vf", ",".join(chain + [f"fps={a.out_fps}"]),
           "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-af", "loudnorm=I=-24:TP=-3",
           "-movflags", "+faststart", tmp]
    subprocess.run(cmd, check=True)
    # strip any display-matrix the muxer carried over so players don't rotate it again
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-display_rotation", "0", "-i", tmp,
                    "-c", "copy", "-movflags", "+faststart", a.out], check=True)
    os.remove(tmp)
    if a.log:
        with open(a.log, "a") as fh:
            fh.write(f"{os.path.basename(a.out)}\t{a.src}\t{a.start}\t{a.start + a.dur:.2f}\n")
    print(f"{a.out}: {a.src} {fmt_t(a.start)} +{a.dur}s (file t0 = {a.start})")


def _debug_sheet(clip, rows, out, every=10):
    cap = cv2.VideoCapture(clip)
    tiles, i = [], 0
    while True:
        ok, f = cap.read()
        if not ok:
            break
        if i % every == 0 and i < len(rows):
            t, x, top, h, found = rows[i]
            head = top - 0.55 * h
            col = (0, 0, 255) if found else (0, 165, 255)
            cv2.rectangle(f, (int(x - h * 0.45), int(top)), (int(x + h * 0.45), int(top + h)), col, 3)
            cv2.circle(f, (int(x), int(head)), 10, (255, 0, 255), -1)
            y0 = int(max(0, min(f.shape[0] - 700, top - 350)))
            c = cv2.resize(f[y0:y0 + 700], (432, 280))
            cv2.putText(c, f"{t:.2f}", (6, 270), 0, 0.6, (60, 60, 255), 2)
            tiles.append(c)
        i += 1
    if tiles:
        cv2.imwrite(out, _tile(tiles, 6), [cv2.IMWRITE_JPEG_QUALITY, 85])
        print("debug sheet ->", out)


def cmd_track(a):
    ranges = color_ranges(a)
    cap = cv2.VideoCapture(a.clip)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    W, H = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) // 2, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) // 2
    fr = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        fr.append(cv2.resize(f, (W, H)))
    if not fr:
        sys.exit("no frames")
    k0 = min(len(fr) - 1, int(round(a.seed_t * fps)))
    order = list(range(k0, len(fr))) + list(range(k0 - 1, -1, -1))
    res, px, py, last_h = {}, a.x / 2, a.y / 2, 40.0
    for i in order:
        if i == k0 - 1:  # backward pass restarts at the seed
            px, py = res[k0][1] / 2, res[k0][5] / 2
        hsv = cv2.cvtColor(fr[i], cv2.COLOR_BGR2HSV)
        g = cv2.morphologyEx(mask(hsv, ranges), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        k, _, st, cen = cv2.connectedComponentsWithStats(g)
        best, bestd = None, 1e9
        for j in range(1, k):
            x, y, w, h, ar = st[j]
            if ar < 15 or y > H * 0.73:
                continue
            cx, cy = cen[j]
            dist = math.hypot(cx - px, cy - py)
            d = dist - 0.15 * ar ** 0.5
            if dist < a.radius and d < bestd:
                best, bestd = (x, y, w, h, cx, cy), d
        t = round(i / fps, 4)
        if best:
            x, y, w, h, cx, cy = best
            for _ in range(2):  # logos/print split the shirt: merge nearby pieces
                m = 0.6 * max(w, h)
                for j in range(1, k):
                    x2, y2, w2, h2, a2 = st[j]
                    if a2 >= 8 and x2 < x + w + m and x2 + w2 > x - m and y2 < y + h + m and y2 + h2 > y - m:
                        nx, ny = min(x, x2), min(y, y2)
                        w, h = max(x + w, x2 + w2) - nx, max(y + h, y2 + h2) - ny
                        x, y = nx, ny
            px, py, last_h = x + w / 2, cy, h
            res[i] = [t, float(px * 2), float(y * 2), float(h * 2), 1, float(py * 2)]
        else:
            res[i] = [t, float(px * 2), None, float(last_h * 2), 0, float(py * 2)]
    rows = [res[i][:5] for i in range(len(fr))]
    ys = np.array([r[2] if r[2] is not None else np.nan for r in rows], float)
    ok = ~np.isnan(ys)
    if ok.any():
        idx = np.arange(len(ys))
        ys = np.interp(idx, idx[ok], ys[ok])
    for r, y in zip(rows, ys):
        r[2] = float(y)
    json.dump(rows, open(a.out, "w"))
    found = int(sum(r[4] for r in rows))
    print(f"{a.clip}: {len(rows)} frames, found {found} ({100 * found // len(rows)}%) -> {a.out}")
    if a.debug:
        _debug_sheet(a.clip, rows, a.debug)


def cmd_keys(a):
    """keys: 't:x:head_y,...' in clip-file time -> track rows (head = top - 0.55h)."""
    keys = sorted(tuple(float(v) for v in k.split(":")) for k in a.keys.split(","))
    cap = cv2.VideoCapture(a.clip)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    rows = []
    for i in range(n):
        t = i / fps
        x, hd = float(np.interp(t, [k[0] for k in keys], [k[1] for k in keys])), \
            float(np.interp(t, [k[0] for k in keys], [k[2] for k in keys]))
        rows.append([round(t, 4), x, hd + 0.55 * a.shirt_h, a.shirt_h, 1])
    json.dump(rows, open(a.out, "w"))
    print(f"{len(rows)} rows from {len(keys)} keys -> {a.out}")
    if a.debug:
        _debug_sheet(a.clip, rows, a.debug)


def _smooth(arr, sigma):
    r = int(3 * sigma) + 1
    k = np.exp(-(np.arange(-r, r + 1) ** 2) / (2 * sigma * sigma))
    num = np.convolve(np.pad(arr, r, mode="edge"), k, mode="valid")
    return num / k.sum()


def cmd_camkeys(a):
    rows = json.load(open(a.track))
    xs = np.array([r[1] for r in rows]); tops = np.array([r[2] for r in rows]); hs = np.array([r[3] for r in rows])
    camx, camy = _smooth(xs, 8), _smooth(tops + 0.9 * hs, 10)
    tagx, head = _smooth(xs, 2), _smooth(tops - 0.55 * hs, 3)
    n = int(round(a.dur * a.rate_hz))
    keys = []
    for i in range(n + 1):
        T = a.at + i / a.rate_hz
        f = min(len(rows) - 1.001, (a.media_start + (T - a.at) * a.playback_rate) * a.fps)
        j, w = int(f), f - int(f)
        lerp = lambda arr: float(arr[j] * (1 - w) + arr[j + 1] * w)
        keys.append([round(T, 3), round(lerp(camx), 1), round(lerp(camy), 1),
                     round(lerp(tagx), 1), round(lerp(head) + a.tag_gap / a.zoom, 1)])
    out = {"zoom": a.zoom, "keys": keys}
    s = json.dumps(out)
    if a.out:
        open(a.out, "w").write(s)
    print(s if not a.out else f"{len(keys)} keys -> {a.out}")


# ---------------------------------------------------------------- cli
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("probe"); p.add_argument("files", nargs="+"); p.set_defaults(fn=cmd_probe)

    p = sp.add_parser("pick-color")
    p.add_argument("src"); p.add_argument("--t", type=float, required=True)
    p.add_argument("--x", type=int, required=True); p.add_argument("--y", type=int, required=True)
    p.add_argument("--radius", type=int, default=6)
    p.add_argument("--dh", type=int, default=12); p.add_argument("--ds", type=int, default=70)
    p.add_argument("--dv", type=int, default=80)
    p.set_defaults(fn=cmd_pick_color)

    p = sp.add_parser("scan"); p.add_argument("src"); p.add_argument("out")
    add_color_args(p)
    p.add_argument("--fps", type=float, default=5); p.add_argument("--width", type=int, default=270)
    p.add_argument("--start", type=float); p.add_argument("--dur", type=float)
    p.set_defaults(fn=cmd_scan)

    p = sp.add_parser("candidates"); p.add_argument("scan")
    p.add_argument("--top", type=int, default=40); p.add_argument("--min-area", type=int, default=25)
    p.add_argument("--near", type=float, help="sort the top results by distance to this time (s)")
    p.add_argument("--out"); p.set_defaults(fn=cmd_candidates)

    p = sp.add_parser("sheet"); p.add_argument("src"); p.add_argument("out")
    p.add_argument("--start", type=float, required=True); p.add_argument("--dur", type=float, default=6)
    p.add_argument("--fps", type=float, default=2); p.add_argument("--cols", type=int, default=6)
    p.add_argument("--crop", help="x,y,w,h in full upright pixels")
    p.add_argument("--tile", type=int, default=360, help="tile width px")
    p.add_argument("--grid", action="store_true", help="draw full-frame pixel gridlines every 100px")
    p.set_defaults(fn=cmd_sheet)

    p = sp.add_parser("cut"); p.add_argument("src"); p.add_argument("out")
    p.add_argument("--start", type=float, required=True); p.add_argument("--dur", type=float, required=True)
    p.add_argument("--width", type=int, default=1080); p.add_argument("--out-fps", type=int, default=30)
    p.add_argument("--log", help="append 'name src in out' to this file"); p.set_defaults(fn=cmd_cut)

    p = sp.add_parser("track"); p.add_argument("clip"); p.add_argument("out")
    add_color_args(p)
    p.add_argument("--x", type=float, required=True); p.add_argument("--y", type=float, required=True)
    p.add_argument("--seed-t", type=float, default=0.0, help="clip time where (x,y) is on the player's shirt")
    p.add_argument("--radius", type=float, default=90, help="max jump per frame, half-res px")
    p.add_argument("--debug", help="write a check sheet (red box = shirt, magenta dot = head)")
    p.set_defaults(fn=cmd_track)

    p = sp.add_parser("keys"); p.add_argument("clip"); p.add_argument("out")
    p.add_argument("--keys", required=True, help="'t:x:head_y,...' clip time, full-res px")
    p.add_argument("--shirt-h", type=float, default=45); p.add_argument("--debug")
    p.set_defaults(fn=cmd_keys)

    p = sp.add_parser("camkeys"); p.add_argument("track")
    p.add_argument("--at", type=float, required=True, help="timeline start (s) of the clip")
    p.add_argument("--dur", type=float, required=True, help="timeline duration (s)")
    p.add_argument("--media-start", type=float, default=0.0); p.add_argument("--playback-rate", type=float, default=1.0)
    p.add_argument("--zoom", type=float, default=1.6); p.add_argument("--fps", type=float, default=30)
    p.add_argument("--rate-hz", type=float, default=15, help="keyframes per second")
    p.add_argument("--tag-gap", type=float, default=26, help="px between head and tag point, output space")
    p.add_argument("--out"); p.set_defaults(fn=cmd_camkeys)

    a = ap.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found on PATH")
    a.fn(a)


if __name__ == "__main__":
    main()
