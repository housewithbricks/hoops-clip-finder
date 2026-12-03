"""A search session over whole recordings, with no timestamps needed.

  who     numbered gallery of everyone wearing the colour -> person picks themselves
  search  scan every file (cached) and merge several detectors into one ranked list
  review  next batch of unseen candidates -> preview clips + a numbered board image
  mark    record the person's verdict on a candidate (yes / no / not-me / maybe)

All state lives in one work directory:
  scans/<file>.<colour>.json   cached scans
  who.json, who.jpg            identity gallery
  candidates.json              ranked, merged candidates
  marks.json                   verdicts + notes, and which candidates were already shown
  review/batch-N.jpg, review/<id>.mp4
"""
import hashlib, json, math, os

import numpy as np
import cv2

from . import find
from .video import cut, ffprobe, fmt_t, frames


# ---------------------------------------------------------------- state
def _load(path, default):
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return default


def _save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(obj, fh, indent=1)
    os.replace(tmp, path)


def scan_cached(work, src, ranges, fps=5.0):
    key = hashlib.sha1(json.dumps(ranges).encode()).hexdigest()[:8]
    os.makedirs(os.path.join(work, "scans"), exist_ok=True)
    path = os.path.join(work, "scans", f"{os.path.basename(src)}.{key}.json")
    d = _load(path, None)
    if d is None:
        print(f"scanning {src} (one pass, cached) ...", flush=True)
        d = find.scan(src, ranges, fps=fps)
        _save(path, d)
    return d


def _label(img, text):
    cv2.rectangle(img, (0, 0), (img.shape[1], 34), (0, 0, 0), -1)
    cv2.putText(img, text, (8, 24), 0, 0.62, (255, 255, 255), 2)


def _crop_at(src, info, t, cx, cy, w, h, out_w):
    f = next(frames(src, info["upright"][0], start=max(0.0, t), info=info, max_frames=1))
    UW, UH = info["upright"]
    x0 = int(min(max(0, cx - w / 2), UW - w)); y0 = int(min(max(0, cy - h / 2), UH - h))
    c = f[y0:y0 + h, x0:x0 + w]
    return np.ascontiguousarray(cv2.resize(c, (out_w, int(h * out_w / w))))


# ---------------------------------------------------------------- who
def who(work, files, ranges, n=12, min_gap=15.0):
    """Gallery of the biggest (closest) appearances of the colour, spread across the footage."""
    picks = []
    per_file = max(1, n // len(files) + 1)
    for src in files:
        d = scan_cached(work, src, ranges)
        sc, H = d["scale"], d.get("height", 480)
        end = d["rows"][-1][0] if d["rows"] else 0
        fixed = find.static_cells(d["rows"], 1, min_area=20)
        best = []
        for t, jerseys, _ in d["rows"]:
            if t < min(10.0, 0.05 * end) or t > end - min(10.0, 0.05 * end):  # phone set down / picked up
                continue
            big = [j for j in jerseys if j[4] >= 20 and j[3] < 0.25 * H and not find.is_static(j, fixed)]
            if big:
                x, y, w, h, a = max(big, key=lambda j: j[3])
                best.append((h, t, (x + w / 2) * sc, (y + h / 2) * sc, h * sc))
        best.sort(reverse=True)
        chosen = []
        for h, t, cx, cy, hh in best:
            if all(abs(t - c[1]) >= min_gap for c in chosen):
                chosen.append((h, t, cx, cy, hh))
            if len(chosen) >= per_file:
                break
        picks += [{"file": src, "t": t, "x": round(cx), "y": round(cy), "shirt_h": round(hh)}
                  for _, t, cx, cy, hh in chosen]
    picks = picks[:n]
    tiles = []
    for i, p in enumerate(picks, 1):
        info = ffprobe(p["file"])
        side = int(max(260, p["shirt_h"] * 5))
        c = _crop_at(p["file"], info, p["t"], p["x"], p["y"] + p["shirt_h"] * 0.6, side, int(side * 1.4), 260)
        _label(c, f"#{i} {os.path.basename(p['file'])[:12]} {fmt_t(p['t'])}")
        tiles.append(c)
        p["n"] = i
    _save(os.path.join(work, "who.json"), picks)
    if tiles:
        cv2.imwrite(os.path.join(work, "who.jpg"), find.tile(tiles, 4), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return picks


# ---------------------------------------------------------------- search
def _near(scan_data, min_h_frac=0.045, min_dur=1.4, max_dur=6.0):
    """Segments where the jersey is large (player close to camera) for a while: good footage."""
    sc, fps, H = scan_data["scale"], scan_data["fps"], scan_data.get("height", 480)
    fixed = find.static_cells(scan_data["rows"], 1, min_area=20)
    seg, out = [], []
    for t, jerseys, _ in scan_data["rows"] + [[1e9, [], []]]:
        big = [j for j in jerseys if j[3] >= min_h_frac * H and j[4] >= 20 and not find.is_static(j, fixed)]
        if big and (not seg or t - seg[0][0] < max_dur):
            seg.append((t, max(big, key=lambda j: j[3])))
            continue
        if seg and seg[-1][0] - seg[0][0] >= min_dur:
            mid = seg[len(seg) // 2][1]
            out.append({"start": seg[0][0], "end": seg[-1][0], "x": round((mid[0] + mid[2] / 2) * sc),
                        "shirt_top": round(mid[1] * sc), "shirt_h": round(mid[3] * sc),
                        "score": round((seg[-1][0] - seg[0][0]) * (1 + max(s[1][3] for s in seg) / 20), 1)})
        seg = [(t, max(big, key=lambda j: j[3]))] if big else []
    return out


def _sat(x, cap):
    """Soft cap: grows like x for small x, levels off at cap. Keeps order without letting one signal dominate."""
    return cap * (1 - math.exp(-x / cap))


def _skipped(c, skips):
    return any(os.path.basename(c["file"]).startswith(f) and a <= c["t"] <= b for f, a, b in skips)


def search(work, files, ranges, mode="mine"):
    """mode 'mine': the player's shots + close-up footage of them; 'any': anyone's shots."""
    marks = _load(os.path.join(work, "marks.json"), {"marks": {}, "shown": []})
    cands = []
    for src in files:
        d = scan_cached(work, src, ranges)
        base = os.path.splitext(os.path.basename(src))[0]
        air = find.shots_in_air(d, top=400)
        end = d["rows"][-1][0] if d["rows"] else 0
        margin = min(8.0, 0.05 * end)
        edge = lambda t: t < margin or t > end - margin  # phone being set down / picked up
        if mode == "mine":
            held = find.candidates(d, top=400)
            for c in held:
                # the player's ball goes up within ~2 s of them holding it high -> their shot
                # ...and the flight starts near them (not a shot across the court)
                W = d["width"] * d["scale"]
                follow = [a for a in air if c["start"] - 0.4 <= a["start"] <= c["end"] + 2.0
                          and abs(a["x"] - c["x"]) < 0.25 * W]
                kind = "my-shot" if follow else "my-ball"
                # a held ball followed by a flight is the signal; cap both so long noisy holds
                # (dribbling near the camera) or long noisy "flights" (ceiling) can't dominate
                score = _sat(c["score"], 20) + (25 + 2 * _sat(follow[0]["score"], 10) if follow else 0)
                if edge(c["start"]):
                    continue
                cands.append({"file": src, "t": c["start"], "kind": kind, "score": round(score, 1),
                              "show_t": follow[0]["start"] if follow else c["start"] + 0.3,
                              "x": c["x"], "y": c["shirt_top"] + c["shirt_h"] // 2, "shirt_h": c["shirt_h"]})
            for c in _near(d):
                if edge(c["start"]):
                    continue
                cands.append({"file": src, "t": c["start"], "kind": "close-up", "score": c["score"],
                              "x": c["x"], "y": c["shirt_top"] + c["shirt_h"] // 2, "shirt_h": c["shirt_h"],
                              "dur": round(c["end"] - c["start"], 1)})
        else:
            for a in air:
                if edge(a["start"]):
                    continue
                cands.append({"file": src, "t": max(0.0, a["start"] - 0.6), "kind": "shot", "score": a["score"],
                              "show_t": a["start"],
                              "x": a["x"], "y": a["ball_top"] + 350, "shirt_h": 0})
        for c in cands:
            c.setdefault("id", f"{base}@{c['t']:.1f}")
    # merge candidates in the same file within 3 s: keep the best, remember the other kinds
    cands.sort(key=lambda c: (c["file"], c["t"]))
    merged = []
    for c in cands:
        m = merged[-1] if merged else None
        if m and m["file"] == c["file"] and c["t"] - m["_t0"] <= 3.0:
            m["kinds"] = sorted(set(m["kinds"]) | {c["kind"]})
            if c["score"] > m["score"]:
                keep = {k: c[k] for k in ("t", "kind", "score", "x", "y", "shirt_h", "id", "show_t") if k in c}
                m.update(keep)
            continue
        c["kinds"] = [c["kind"]]
        c["_t0"] = c["t"]
        merged.append(c)
    for c in merged:
        c.pop("_t0", None)
    merged.sort(key=lambda c: -c["score"])
    for c in merged:
        c["verdict"] = marks["marks"].get(c["id"], {}).get("verdict")
    _save(os.path.join(work, "candidates.json"), merged)
    return merged


# ---------------------------------------------------------------- review
def review(work, batch=6, pre=2.5, post=3.5, include_shown=False, kinds=None, spread=30.0):
    """Next batch: best unseen candidates, at least `spread` s apart so one busy minute can't fill it."""
    cands = _load(os.path.join(work, "candidates.json"), [])
    marks = _load(os.path.join(work, "marks.json"), {"marks": {}, "shown": []})
    pool = [c for c in cands if c["id"] not in marks["marks"]
            and (include_shown or c["id"] not in marks["shown"])
            and not _skipped(c, marks.get("skip", []))
            and (not kinds or set(kinds) & set(c["kinds"]))]
    picked = []
    for c in pool:
        if all(c["file"] != p["file"] or abs(c["t"] - p["t"]) >= spread for p in picked):
            picked.append(c)
        if len(picked) >= batch:
            break
    if not picked:
        return [], None
    rdir = os.path.join(work, "review")
    os.makedirs(rdir, exist_ok=True)
    n_batch = len([f for f in os.listdir(rdir) if f.startswith("batch-") and f.endswith(".json")]) + 1
    tiles = []
    for i, c in enumerate(picked, 1):
        info = ffprobe(c["file"])
        safe = c["id"].replace("/", "_").replace("@", "_")
        clip = os.path.join(rdir, f"{safe}.mp4")
        if not os.path.exists(clip):
            cut(c["file"], clip, max(0.0, c["t"] - pre), pre + post, width=540)
        side = int(max(360, (c.get("shirt_h") or 60) * 6))
        img = _crop_at(c["file"], info, c.get("show_t", c["t"] + 0.3), c["x"], c["y"] - side * 0.15, side, int(side * 1.3), 300)
        _label(img, f"{i}. {fmt_t(c['t'])} {c['kind']}")
        tiles.append(img)
        # strip for Claude to pre-screen: the player and the air above them, 1 s before to 2 s after
        strip = os.path.join(rdir, f"{safe}.strip.jpg")
        if not os.path.exists(strip):
            UW, UH = info["upright"]
            w, h = min(UW, 720), min(UH, 1000)
            x0 = int(min(max(0, c["x"] - w / 2), UW - w)); y0 = int(min(max(0, c["y"] - 0.75 * h), UH - h))
            t0 = max(0.0, c.get("show_t", c["t"]) - 1.0)
            find.sheet(c["file"], strip, t0, dur=3.0, fps=3, cols=9, crop=(x0, y0, w, h), tile_w=200)
        c["preview"] = os.path.abspath(clip)
        c["strip"] = os.path.abspath(strip)
        c["n"] = i
        marks["shown"].append(c["id"])
    board = os.path.join(rdir, f"batch-{n_batch}.jpg")
    cv2.imwrite(board, find.tile(tiles, 3), [cv2.IMWRITE_JPEG_QUALITY, 85])
    _save(os.path.join(work, "marks.json"), marks)
    _save(os.path.join(rdir, f"batch-{n_batch}.json"), picked)
    return picked, os.path.abspath(board)


VERDICTS = ("yes", "no", "not-me", "maybe")


def skip(work, file_prefix, start, end):
    """Exclude a stretch of a file from future batches (warm-ups, a break, a different game)."""
    marks = _load(os.path.join(work, "marks.json"), {"marks": {}, "shown": []})
    marks.setdefault("skip", []).append([file_prefix, float(start), float(end)])
    _save(os.path.join(work, "marks.json"), marks)
    return marks["skip"]


def mark(work, cid, verdict, note=""):
    if verdict not in VERDICTS:
        raise ValueError(f"verdict must be one of {VERDICTS}")
    marks = _load(os.path.join(work, "marks.json"), {"marks": {}, "shown": []})
    marks["marks"][cid] = {"verdict": verdict, "note": note}
    _save(os.path.join(work, "marks.json"), marks)
    return marks
