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
def _strip_box(c, info):
    """Framed on the player: ~9 shirt-heights tall, most of it above them for the ball's flight."""
    UW, UH = info["upright"]
    h = int(min(UH, max(420, min(900, (c.get("shirt_h") or 60) * 9))))
    w = int(min(UW, h * 0.8))
    x0 = int(min(max(0, c["x"] - w / 2), UW - w)); y0 = int(min(max(0, c["y"] - 0.6 * h), UH - h))
    return x0, y0, w, h


def _covered(img):
    """Lens partly covered (bag, hand) or in the dark: a big share of near-black pixels."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return (g < 35).mean() > 0.3 or g.mean() < 40


def who(work, files, ranges, n=12, min_gap=15.0):
    """Gallery of the biggest (closest) appearances of the colour, spread across files and time."""
    per_file = {}
    for src in files:
        d = scan_cached(work, src, ranges)
        sc, H = d["scale"], d.get("height", 480)
        end = d["rows"][-1][0] if d["rows"] else 0
        margin = min(10.0, 0.05 * end)  # phone being set down / picked up
        fixed = find.static_cells(d["rows"], 1, min_area=20)
        best = []
        for t, jerseys, _ in d["rows"]:
            if t < margin or t > end - margin:
                continue
            big = [j for j in jerseys if j[4] >= 20 and j[3] < 0.25 * H and find.torso_like(j)
                   and not find.is_static(j, fixed)]
            if big:
                x, y, w, h, a = max(big, key=lambda j: j[3])
                best.append((h, t, (x + w / 2) * sc, (y + h / 2) * sc, h * sc))
        best.sort(reverse=True)
        chosen = []
        for h, t, cx, cy, hh in best:
            if all(abs(t - c[1]) >= min_gap for c in chosen):
                chosen.append((h, t, cx, cy, hh))
            if len(chosen) >= n:
                break
        per_file[src] = [{"file": src, "t": t, "x": round(cx), "y": round(cy), "shirt_h": round(hh)}
                         for _, t, cx, cy, hh in chosen]
    # round-robin over files so every recording gets a fair share; drop blurry/dark crops
    picks, tiles, infos = [], [], {}
    queues = [list(v) for v in per_file.values()]
    while len(picks) < n and any(queues):
        for q in queues:
            while q and len(picks) < n:
                p = q.pop(0)
                info = infos.setdefault(p["file"], ffprobe(p["file"]))
                side = int(max(260, p["shirt_h"] * 5))
                c = _crop_at(p["file"], info, p["t"], p["x"], p["y"] + p["shirt_h"] * 0.6, side, int(side * 1.4), 260)
                if _covered(c):  # lens in a bag or against a hand
                    continue
                p["n"] = len(picks) + 1
                _label(c, f"#{p['n']} {os.path.basename(p['file'])[:12]} {fmt_t(p['t'])}")
                picks.append(p)
                tiles.append(c)
                break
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
        big = [j for j in jerseys if j[3] >= min_h_frac * H and j[4] >= 20 and find.torso_like(j)
               and not find.is_static(j, fixed)]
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


def _same_wrong_player(c, cands, verdicts, secs=10.0, px=220):
    """A 'not-me' usually stays in the same spot for a while: hide candidates near one."""
    by_id = {x["id"]: x for x in cands}
    for cid, v in verdicts.items():
        o = by_id.get(cid)
        if not o or o["file"] != c["file"]:
            continue
        if abs(o["t"] - c["t"]) <= 4.0:  # same moment as one already judged, whatever the verdict
            return True
        if v.get("verdict") == "not-me" and abs(o["t"] - c["t"]) <= secs and abs(o["x"] - c["x"]) <= px:
            return True
    return False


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
        # start: phone being set down. end: someone walking up to stop the recording (looks like a
        # big, close-up player and outranks real plays), so the tail margin is longer.
        head, tail = min(8.0, 0.05 * end), min(30.0, 0.05 * end)
        edge = lambda t: t < head or t > end - tail
        if mode == "mine":
            held = find.candidates(d, top=400)
            for c in held:
                # A shot is a SHORT hold (gather -> release, <1 s) with a flight that starts as the hold
                # ends, near the player. Measured on real games: shots held 1-4 frames at 5 fps with the
                # flight starting -0.8..+2 s after; false hits held 12-46 frames (dribbling, walking with
                # the ball) and the "flight" began seconds before the hold ended.
                W = d["width"] * d["scale"]
                follow = [a for a in air if c["end"] - 0.8 <= a["start"] <= c["end"] + 2.0
                          and abs(a["x"] - c["x"]) < 0.25 * W]
                if follow:
                    a = max(follow, key=lambda a: a["score"])
                    kind = "my-shot"
                    score = 40 + 2 * _sat(a["score"], 10) - 1.5 * max(0, c["frames"] - 4)
                else:
                    kind = "my-ball"
                    score = _sat(c["score"], 20)
                if edge(c["start"]):
                    continue
                cands.append({"file": src, "t": c["start"], "kind": kind, "score": round(score, 1),
                              "show_t": a["start"] if follow else c["start"] + 0.3,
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
            and not _same_wrong_player(c, cands, marks["marks"])
            and (not kinds or set(kinds) & set(c["kinds"]))]
    picked, infos = [], {}
    for c in pool:
        if not all(c["file"] != p["file"] or abs(c["t"] - p["t"]) >= spread for p in picked):
            continue
        info = infos.setdefault(c["file"], ffprobe(c["file"]))
        f = next(frames(c["file"], 540, start=c.get("show_t", c["t"]), info=info, max_frames=1), None)
        if f is not None:
            k = 540 / info["upright"][0]
            x0, y0, w, h = (int(v * k) for v in _strip_box(c, info))
            f = f[y0:y0 + h, x0:x0 + w]
        if f is None or _covered(f):  # camera covered, in a bag, or pointed at the floor
            marks["marks"][c["id"]] = {"verdict": "no", "note": "auto: camera covered or dark"}
            continue
        picked.append(c)
        if len(picked) >= batch:
            break
    if not picked:
        _save(os.path.join(work, "marks.json"), marks)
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
            x0, y0, w, h = _strip_box(c, info)
            # from the start of the hold (or 1 s before the flight) for 4 s: gather, release and the ball's path
            t0 = max(0.0, min(c["t"], c.get("show_t", c["t"]) - 1.0))
            find.sheet(c["file"], strip, t0, dur=4.0, fps=2.5, cols=10, crop=(x0, y0, w, h), tile_w=190)
        c["preview"] = os.path.abspath(clip)
        c["strip"] = os.path.abspath(strip)
        c["n"] = i
        marks["shown"].append(c["id"])
    # all strips stacked, numbered like the board: one image to pre-screen the whole batch
    rows = []
    for c in picked:
        im = cv2.imread(c["strip"])
        if im is None:
            continue
        bar = np.zeros((30, im.shape[1], 3), np.uint8)
        _label(bar, f"{c['n']}. {c['id']}  {c['kind']}")
        rows.append(np.vstack([bar, im]))
    if rows:
        w = max(r.shape[1] for r in rows)
        rows = [cv2.copyMakeBorder(r, 0, 6, 0, w - r.shape[1], cv2.BORDER_CONSTANT) for r in rows]
        cv2.imwrite(os.path.join(rdir, f"batch-{n_batch}.strips.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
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
