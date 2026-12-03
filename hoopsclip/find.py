"""Finding plays: colour picking, whole-video scans, candidate ranking, contact sheets."""
import json, math, sys

import numpy as np
import cv2

from .video import BALL, ffprobe, frames, mask, fmt_t


def pick_color(src, t, x, y, radius=6, dh=12, ds=70, dv=80, hint=None, search=70):
    """HSV range for the shirt at (x, y). With `hint` (a loose colour range), sample only the
    hint-coloured pixels within `search` px - robust when (x, y) is only roughly on the shirt."""
    info = ffprobe(src)
    f = next(frames(src, info["upright"][0], start=t, info=info, max_frames=1))
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    patch = hsv[max(0, y - radius):y + radius + 1, max(0, x - radius):x + radius + 1].reshape(-1, 3)
    if hint:
        win = hsv[max(0, y - search):y + search + 1, max(0, x - search):x + search + 1]
        m = mask(win, hint) > 0
        if m.sum() >= 30:
            patch = win[m]
    h, s, v = [int(np.median(patch[:, i])) for i in range(3)]
    # shirts swing from shadow to direct light, so keep the top of S and V open
    lo = [max(0, h - dh), max(40, s - ds), max(40, v - dv)]
    hi = [min(180, h + dh), 255, 255]
    rng = [[lo, hi]]
    if h - dh < 0:
        rng = [[[0, lo[1], lo[2]], hi], [[180 + h - dh, lo[1], lo[2]], [180, 255, 255]]]
    return (h, s, v), rng


def scan(src, ranges, fps=5.0, width=270, start=None, dur=None):
    """Per-frame jersey-colour and ball-colour blobs, in decode pixels (scale back with `scale`)."""
    info = ffprobe(src)
    scale = info["upright"][0] / width
    rows = []
    for i, f in enumerate(frames(src, width, start=start, dur=dur, fps=fps, info=info)):
        hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        H = f.shape[0]
        g = cv2.morphologyEx(mask(hsv, ranges), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        _, _, st, _ = cv2.connectedComponentsWithStats(g)
        jerseys = [[int(x), int(y), int(w), int(h), int(a)] for x, y, w, h, a in st[1:]
                   if a >= 6 and y < H * 0.8]  # skip shoes/reflections low in frame
        _, _, st2, _ = cv2.connectedComponentsWithStats(mask(hsv, BALL))
        balls = [[int(x), int(y), int(w), int(h), int(a)] for x, y, w, h, a in st2[1:]
                 if 2 <= a <= 120 and max(w, h) <= 3 * min(w, h) + 2]
        rows.append([round((start or 0) + i / fps, 3), jerseys, balls])
    height = int(round(info["upright"][1] / scale))
    return {"src": src, "fps": fps, "scale": scale, "width": width, "height": height, "rows": rows}


def static_cells(rows, idx, cell=10, frac=0.08, min_area=0, min_secs=20.0):
    """Grid cells where blobs of kind idx (1 = jersey, 2 = ball) sit in > frac of all frames and
    for at least min_secs in total: fixed objects (bags, signs, walls, rim), not players or the ball.
    min_secs stops a short clip's only player from being called furniture."""
    occ = {}
    for r in rows:
        for x, y, w, h, a in r[idx]:
            if a >= min_area:
                k = (int((x + w / 2) // cell), int((y + h / 2) // cell))
                occ[k] = occ.get(k, 0) + 1
    fps = (len(rows) - 1) / max(1e-6, rows[-1][0] - rows[0][0]) if len(rows) > 1 else 1.0
    need = max(frac * max(1, len(rows)), min_secs * fps)
    return {k for k, v in occ.items() if v > need}


def torso_like(blob):
    """Shirts are about as tall as wide or taller; shoes, socks and shorts stripes are flat and wide."""
    return blob[2] <= 1.4 * blob[3]


def is_static(blob, static, cell=10):
    x, y, w, h, _ = blob
    return (int((x + w / 2) // cell), int((y + h / 2) // cell)) in static


def candidates(scan_data, min_area=25, top=40, near=None):
    """Rank moments where a ball blob sits just above a jersey blob (gather / shot pocket)."""
    sc, rows = scan_data["scale"], scan_data["rows"]
    fixed = static_cells(rows, 1, min_area=min_area)
    held = {}
    for t, jerseys, balls in rows:
        best = None
        for gx, gy, gw, gh, ga in jerseys:
            if ga < min_area or not torso_like((gx, gy, gw, gh, ga)) or is_static((gx, gy, gw, gh, ga), fixed):
                continue
            gcx = gx + gw / 2
            for bx, by, bw, bh, _ in balls:
                bcx, bcy = bx + bw / 2, by + bh / 2
                if gy - 1.6 * gh < bcy < gy + 0.2 * gh and abs(bcx - gcx) < 0.9 * gw + 3:
                    if best is None or ga > best[4]:
                        best = (gcx, gy, gw, gh, ga)
        if best:
            held[t] = best
    gap = 3.0 / scan_data["fps"] + 1e-6
    ev = []
    for t in sorted(held):
        if ev and t - ev[-1][-1] <= gap:
            ev[-1].append(t)
        else:
            ev.append([t])
    out = []
    for e in ev:
        gcx, gy, gw, gh, _ = held[e[len(e) // 2]]
        score = len(e) * (1 + max(held[t][3] for t in e) / 20)
        out.append({"start": e[0], "end": e[-1], "frames": len(e), "score": round(score, 1),
                    "x": round(gcx * sc), "shirt_top": round(gy * sc), "shirt_h": round(gh * sc)})
    out.sort(key=lambda r: -r["score"])
    out = out[:top]
    if near is not None:
        out.sort(key=lambda r: abs(r["start"] - near))
    return out


def shots_in_air(scan_data, top=40, near=None, sky=0.42, static_frac=0.08, cell=6, min_frames=2,
                 edge=0.05, max_area=60, min_rise=0.02):
    """Rank moments where a ball flies above head height: shots by anyone, no jersey needed.

    Orange things that never move (rim, wood ceiling, signs) are learned from the whole scan
    and ignored; what is left above `sky` (fraction of frame height) moving between frames is
    treated as a ball in flight.
    """
    rows, sc, fps = scan_data["rows"], scan_data["scale"], scan_data["fps"]
    if not rows:
        return []
    W = scan_data["width"]
    H = scan_data.get("height") or round(W * 16 / 9)
    occ = {}
    for _, _, balls in rows:
        for bx, by, bw, bh, _ in balls:
            key = (int((bx + bw / 2) // cell), int((by + bh / 2) // cell))
            occ[key] = occ.get(key, 0) + 1
    static = {k for k, v in occ.items() if v > static_frac * len(rows)}
    moving = []
    prev = []
    for t, _, balls in rows:
        cur = []
        for bx, by, bw, bh, ba in balls:
            cx, cy = bx + bw / 2, by + bh / 2
            if (cy > sky * H or ba > max_area or not edge * W < cx < (1 - edge) * W
                    or (int(cx // cell), int(cy // cell)) in static):
                continue  # too low, too big (a shirt), at the frame edge, or never moves (rim, ceiling)
            cur.append((cx, cy))
        hit = [c for c in cur if any(2 <= math.hypot(c[0] - p[0], c[1] - p[1]) <= 40 for p in prev)]
        if hit:
            moving.append((t, hit[0]))
        prev = cur
    ev = []
    gap = 2.0 / fps + 1e-6
    for t, c in moving:
        if ev and t - ev[-1][-1][0] <= gap:
            ev[-1].append((t, c))
        else:
            ev.append([(t, c)])
    out = []
    for e in ev:
        if len(e) < min_frames:
            continue
        ys = [c[1] for _, c in e]
        rise = ys[0] - min(ys)  # a shot goes up before it comes down
        if rise < min_rise * H and max(ys) - min(ys) < 2 * min_rise * H:
            continue
        out.append({"start": e[0][0], "end": e[-1][0], "frames": len(e), "score": round(len(e) + rise / (0.02 * H), 1),
                    "x": round(e[0][1][0] * sc), "ball_top": round(min(ys) * sc)})
    out.sort(key=lambda r: -r["score"])
    out = out[:top]
    if near is not None:
        out.sort(key=lambda r: abs(r["start"] - near))
    return out


def tile(imgs, cols, pad=4):
    h0, w0 = imgs[0].shape[:2]
    imgs = [x if x.shape[:2] == (h0, w0) else cv2.resize(x, (w0, h0)) for x in imgs]
    rows = []
    for i in range(0, len(imgs), cols):
        row = imgs[i:i + cols] + [np.zeros_like(imgs[0])] * (cols - len(imgs[i:i + cols]))
        rows.append(np.hstack([np.pad(x, ((pad, pad), (pad, pad), (0, 0))) for x in row]))
    return np.vstack(rows)


def draw_grid(img, x0, y0, sc, step=100):
    """Full-frame pixel gridlines on a crop that starts at (x0, y0) and was scaled by sc."""
    h, w = img.shape[:2]
    for gx in range((x0 // step + 1) * step, x0 + int(w / sc), step):
        px = int((gx - x0) * sc)
        cv2.line(img, (px, 0), (px, h), (255, 255, 255), 1)
        cv2.putText(img, str(gx), (px + 2, 14), 0, 0.42, (0, 255, 255), 1)
    for gy in range((y0 // step + 1) * step, y0 + int(h / sc), step):
        py = int((gy - y0) * sc)
        cv2.line(img, (0, py), (w, py), (255, 255, 255), 1)
        cv2.putText(img, str(gy), (2, py - 3), 0, 0.42, (0, 255, 255), 1)


def sheet(src, out, start, dur=6.0, fps=2.0, cols=6, crop=None, tile_w=360, grid=False):
    info = ffprobe(src)
    UW, UH = info["upright"]
    x, y, w, h = crop if crop else (0, 0, UW, UH)
    dec_w = UW if crop else min(UW, 540)
    k = dec_w / UW
    imgs = []
    for i, f in enumerate(frames(src, dec_w, start=start, dur=dur, fps=fps, info=info)):
        c = f[int(y * k):int((y + h) * k), int(x * k):int((x + w) * k)]
        sc = tile_w / c.shape[1]
        c = np.ascontiguousarray(cv2.resize(c, (tile_w, int(c.shape[0] * sc))))
        if grid:
            draw_grid(c, x, y, sc * k)
        t = start + i / fps
        cv2.putText(c, f"{t:.2f}", (6, c.shape[0] - 8), 0, 0.6, (0, 0, 0), 4)
        cv2.putText(c, f"{t:.2f}", (6, c.shape[0] - 8), 0, 0.6, (60, 60, 255), 2)
        imgs.append(c)
    if not imgs:
        sys.exit("no frames decoded (check start/dur)")
    cv2.imwrite(out, tile(imgs, cols), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return len(imgs)


def print_candidates(rows):
    for r in rows:
        where = (f"shirt_top={r['shirt_top']} shirt_h={r['shirt_h']}" if "shirt_h" in r
                 else f"ball_top={r['ball_top']}")
        print(f"{fmt_t(r['start'])}  t={r['start']:<8} frames={r['frames']:<3} score={r['score']:<6} x={r['x']} {where}")
