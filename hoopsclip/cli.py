"""hoops - find your plays (or anyone's good plays) in long basketball recordings.

  probe       size, duration, rotation and HDR transfer of each video
  pick-color  sample a jersey colour at a pixel; prints an HSV range for --hsv
  scan        decode a whole video at low fps; store jersey and ball blobs per frame
  candidates  rank moments to look at:
                --mode mine  ball held above the chosen jersey (your shots/gathers)
                --mode any   ball flying above head height (anyone's shots)
  sheet       contact sheet of a window, full frame or a crop, optional pixel grid
  cut         export a moment as an upright SDR 1080x1920 clip (tone-maps iPhone HDR)
  profile     save who the player is: jersey HSV, second features, a reference crop
  verify      evidence pack for one play: context, release close-up, ball-to-rim follow

No timestamps? Run a session over whole recordings (state lives in --work):
  who         numbered gallery of everyone in the colour; the person picks themselves
  search      scan every file once (cached) and rank candidates from several detectors
  review      next batch of unseen candidates: preview clips + a numbered board image
  mark        record a verdict (yes / no / not-me / maybe) by id or by number on the last board
  skip        leave a stretch out of future batches ("the first 5 minutes are warm-ups")

Coordinates are pixels of the upright full-resolution frame. Times are seconds in the file.
"""
import argparse, json, os, sys

from . import find, session
from .video import cut, ffprobe, fmt_t, require_ffmpeg, resolve_colour


def _colour(a):
    if getattr(a, "profile", None):
        with open(a.profile) as fh:
            return json.load(fh)["hsv"]
    return resolve_colour(getattr(a, "color", None), getattr(a, "hsv", None))


def _clamp_crop(info, x, y, w, h):
    UW, UH = info["upright"]
    w, h = min(w, UW), min(h, UH)
    return [int(min(max(0, x), UW - w)), int(min(max(0, y), UH - h)), int(w), int(h)]


def cmd_probe(a):
    for f in a.files:
        i = ffprobe(f)
        print(f"{f}: {i['width']}x{i['height']} rot={i['rotation']} upright={i['upright'][0]}x{i['upright'][1]} "
              f"dur={i['duration']:.2f}s ({fmt_t(i['duration'])}) transfer={i['transfer'] or 'n/a'} hdr={i['hdr']}")


def cmd_pick_color(a):
    (h, s, v), rng = find.pick_color(a.src, a.t, a.x, a.y, a.radius)
    print(f"median HSV at ({a.x},{a.y}) t={a.t}: {h},{s},{v}")
    if s < 60:
        print("warning: low saturation (white/grey/black kit): colour matching will be weak; "
              "use --mode any and confirm by eye", file=sys.stderr)
    print(json.dumps(rng))


def cmd_scan(a):
    d = find.scan(a.src, _colour(a), fps=a.fps, width=a.width, start=a.start, dur=a.dur)
    with open(a.out, "w") as fh:
        json.dump(d, fh)
    print(f"{a.src}: {len(d['rows'])} frames scanned -> {a.out}")


def cmd_candidates(a):
    with open(a.scan) as fh:
        d = json.load(fh)
    if a.mode == "mine":
        rows = find.candidates(d, min_area=a.min_area, top=a.top, near=a.near)
    else:
        rows = find.shots_in_air(d, top=a.top, near=a.near)
    find.print_candidates(rows)
    if a.out:
        with open(a.out, "w") as fh:
            json.dump(rows, fh, indent=1)


def cmd_sheet(a):
    crop = [int(v) for v in a.crop.split(",")] if a.crop else None
    n = find.sheet(a.src, a.out, a.start, a.dur, a.fps, a.cols, crop, a.tile, a.grid)
    print(f"{n} frames -> {a.out}")


def cmd_who(a):
    picks = session.who(a.work, a.files, _colour(a), n=a.n)
    for p in picks:
        print(f"#{p['n']:<2} {os.path.basename(p['file'])} {fmt_t(p['t'])}  x={p['x']} y={p['y']}")
    print(f"gallery -> {os.path.join(a.work, 'who.jpg')}  (ask: which number is you?)")


def cmd_search(a):
    cands = session.search(a.work, a.files, _colour(a), mode=a.mode)
    kinds = {}
    for c in cands:
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
    print(f"{len(cands)} candidates ({', '.join(f'{k}: {v}' for k, v in sorted(kinds.items()))}) "
          f"-> {os.path.join(a.work, 'candidates.json')}")
    for c in cands[:a.show]:
        print(f"  {c['id']:<22} {c['kind']:<9} score={c['score']:<6} kinds={','.join(c['kinds'])}")


def cmd_review(a):
    picked, board = session.review(a.work, batch=a.batch, include_shown=a.again, spread=a.spread,
                                   kinds=a.kinds.split(",") if a.kinds else None)
    if not picked:
        print("nothing left to review (all candidates marked or shown; try --again or a new search)")
        return
    for c in picked:
        print(f"{c['n']}. {c['id']:<22} {c['kind']:<9} {os.path.basename(c['file'])} {fmt_t(c['t'])}\n     clip  {c['preview']}\n     strip {c['strip']}")
    print(f"board -> {board}")
    print(f"strips -> {board[:-4]}.strips.jpg  (pre-screen these before showing the person anything)")


def cmd_mark(a):
    cid = a.id
    if cid.isdigit():  # number on the most recent review board
        rdir = os.path.join(a.work, "review")
        batches = sorted((f for f in os.listdir(rdir) if f.startswith("batch-") and f.endswith(".json")),
                         key=lambda f: int(f[6:-5]))
        with open(os.path.join(rdir, batches[-1])) as fh:
            cid = {str(c["n"]): c["id"] for c in json.load(fh)}[cid]
    session.mark(a.work, cid, a.verdict, a.note)
    print(f"{cid}: {a.verdict}" + (f" ({a.note})" if a.note else ""))


def _secs(v):
    """'95', '1:35' or '1:02:03' -> seconds."""
    out = 0.0
    for part in str(v).split(":"):
        out = out * 60 + float(part)
    return out


def cmd_skip(a):
    end = _secs(a.end) if a.end != "end" else 1e9
    skips = session.skip(a.work, a.file, _secs(a.start), end)
    print(f"skipping {len(skips)} stretch(es): " + ", ".join(f"{f} {fmt_t(s)}-{'end' if e >= 1e9 else fmt_t(e)}" for f, s, e in skips))


def cmd_profile(a):
    import cv2
    from .video import frames
    a.src, a.out = (a.paths[0], a.paths[1]) if len(a.paths) > 1 else (None, a.paths[0])
    if a.who is not None:
        with open(os.path.join(a.work, "who.json")) as fh:
            p = {str(x["n"]): x for x in json.load(fh)}[str(a.who)]
        a.src, a.t, a.x, a.y = p["file"], p["t"], p["x"], p["y"]
    if a.src is None or a.t is None or a.x is None or a.y is None:
        raise SystemExit("profile needs SRC --t --x --y, or --who N --work DIR")
    hint = resolve_colour(a.color, a.hsv) if (a.who is not None or a.color_hint) else None
    (h, s, v), rng = find.pick_color(a.src, a.t, a.x, a.y, hint=hint)
    info = ffprobe(a.src)
    f = next(frames(a.src, info["upright"][0], start=a.t, info=info, max_frames=1))
    x, y, w, hh = _clamp_crop(info, a.x - 200, a.y - 250, 400, 600)
    ref = os.path.splitext(a.out)[0] + ".ref.jpg"
    cv2.imwrite(ref, f[y:y + hh, x:x + w])
    prof = {"name": a.name, "features": a.features, "hsv": rng, "median_hsv": [h, s, v],
            "ref": {"src": os.path.abspath(a.src), "t": a.t, "x": a.x, "y": a.y}, "ref_image": os.path.abspath(ref)}
    with open(a.out, "w") as fh:
        json.dump(prof, fh, indent=1)
    print(f"profile -> {a.out}  (reference crop {ref})")
    if s < 60:
        print("warning: low-saturation kit; colour will not single this player out", file=sys.stderr)


def cmd_verify(a):
    info = ffprobe(a.src)
    os.makedirs(a.out_dir, exist_ok=True)
    UW = info["upright"][0]
    t0 = max(0.0, a.t - 3)
    packs = {
        # what happens around the play, whole court width
        "1-context.jpg": dict(start=t0, dur=6, fps=2, cols=4, crop=_clamp_crop(info, 0, a.y - 500, UW, 700), tile_w=360),
        # the release: who has the ball, hands, ball leaving them
        "2-release.jpg": dict(start=max(0.0, a.t - 1), dur=3, fps=6, cols=6,
                              crop=_clamp_crop(info, a.x - 260, a.y - 380, 520, 560), tile_w=300, grid=True),
        # the ball's path to the rim and what happens next (putbacks, misses)
        "3-follow.jpg": dict(start=a.t, dur=a.follow, fps=4, cols=6,
                             crop=_clamp_crop(info, a.x - 380, a.y - 560, 760, 720), tile_w=300),
    }
    for name, kw in packs.items():
        find.sheet(a.src, os.path.join(a.out_dir, name), **kw)
    print(f"evidence for {fmt_t(a.t)} in {a.out_dir}: 1-context.jpg 2-release.jpg 3-follow.jpg")
    print("check: right player (colour + second feature) | ball leaves their hands (time) | "
          "ball reaches the rim (time) | make / miss / unclear | best in/out window")


def cmd_cut(a):
    t0 = cut(a.src, a.out, a.start, a.dur, a.width, a.out_fps)
    if a.log:
        with open(a.log, "a") as fh:
            fh.write(f"{os.path.basename(a.out)}\t{a.src}\t{t0:.2f}\t{t0 + a.dur:.2f}\n")
    print(f"{a.out}: {a.src} {fmt_t(t0)} +{a.dur}s (clip t=0 is source t={t0:.2f})")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hoops", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    def colour_args(p):
        p.add_argument("--color", default="green", help="jersey preset: green red yellow blue purple pink orange")
        p.add_argument("--hsv", help="JSON HSV ranges from pick-color (overrides --color)")

    p = sp.add_parser("probe", help="video facts"); p.add_argument("files", nargs="+"); p.set_defaults(fn=cmd_probe)

    p = sp.add_parser("pick-color", help="HSV range from a shirt pixel")
    p.add_argument("src"); p.add_argument("--t", type=float, required=True)
    p.add_argument("--x", type=int, required=True); p.add_argument("--y", type=int, required=True)
    p.add_argument("--radius", type=int, default=6); p.set_defaults(fn=cmd_pick_color)

    p = sp.add_parser("scan", help="per-frame jersey + ball blobs"); p.add_argument("src"); p.add_argument("out")
    colour_args(p)
    p.add_argument("--profile", help="player profile JSON from `profile` (overrides --color/--hsv)")
    p.add_argument("--fps", type=float, default=5); p.add_argument("--width", type=int, default=270)
    p.add_argument("--start", type=float); p.add_argument("--dur", type=float); p.set_defaults(fn=cmd_scan)

    p = sp.add_parser("candidates", help="ranked moments to review"); p.add_argument("scan")
    p.add_argument("--mode", choices=["mine", "any"], default="mine")
    p.add_argument("--top", type=int, default=40); p.add_argument("--min-area", type=int, default=25)
    p.add_argument("--near", type=float, help="order results by distance to this time (s)")
    p.add_argument("--out"); p.set_defaults(fn=cmd_candidates)

    p = sp.add_parser("sheet", help="contact sheet"); p.add_argument("src"); p.add_argument("out")
    p.add_argument("--start", type=float, required=True); p.add_argument("--dur", type=float, default=6)
    p.add_argument("--fps", type=float, default=2); p.add_argument("--cols", type=int, default=6)
    p.add_argument("--crop", help="x,y,w,h in full upright pixels")
    p.add_argument("--tile", type=int, default=360, help="tile width px")
    p.add_argument("--grid", action="store_true", help="full-frame pixel gridlines every 100px")
    p.set_defaults(fn=cmd_sheet)

    p = sp.add_parser("profile", help="save who the player is")
    p.add_argument("paths", nargs="+", metavar="[SRC] OUT", help="SRC OUT, or just OUT with --who")
    p.add_argument("--t", type=float, help="a time where the player is clearly visible")
    p.add_argument("--x", type=int); p.add_argument("--y", type=int, help="a point on their shirt")
    p.add_argument("--who", type=int, help="take the point from gallery number N in --work/who.json")
    colour_args(p)
    p.add_argument("--color-hint", action="store_true",
                   help="sample only --color/--hsv pixels near the point (automatic with --who)")
    p.add_argument("--work", default="work")
    p.add_argument("--name", default="me"); p.add_argument("--features", default="",
                                                           help="what else identifies them: knee sleeve, shoes, hair")
    p.set_defaults(fn=cmd_profile)

    p = sp.add_parser("verify", help="evidence pack for one play"); p.add_argument("src"); p.add_argument("out_dir")
    p.add_argument("--t", type=float, required=True, help="approximate release time")
    p.add_argument("--x", type=int, default=540); p.add_argument("--y", type=int, default=850,
                                                                  help="shooter's shirt position (from candidates/sheet)")
    p.add_argument("--follow", type=float, default=5.0, help="seconds to follow the ball after the release")
    p.set_defaults(fn=cmd_verify)

    p = sp.add_parser("who", help="gallery of everyone in the colour"); p.add_argument("files", nargs="+")
    colour_args(p); p.add_argument("--work", default="work"); p.add_argument("--n", type=int, default=12)
    p.set_defaults(fn=cmd_who)

    p = sp.add_parser("search", help="rank candidates over whole files"); p.add_argument("files", nargs="+")
    colour_args(p); p.add_argument("--profile"); p.add_argument("--work", default="work")
    p.add_argument("--mode", choices=["mine", "any"], default="mine")
    p.add_argument("--show", type=int, default=10); p.set_defaults(fn=cmd_search)

    p = sp.add_parser("review", help="next batch of previews"); p.add_argument("--work", default="work")
    p.add_argument("--batch", type=int, default=6)
    p.add_argument("--kinds", help="only these kinds, e.g. my-shot,close-up")
    p.add_argument("--again", action="store_true", help="include candidates already shown")
    p.add_argument("--spread", type=float, default=30.0, help="min seconds between picks in one batch")
    p.set_defaults(fn=cmd_review)

    p = sp.add_parser("skip", help="leave a stretch out of future batches")
    p.add_argument("file", help="file name or prefix, e.g. IMG_8969"); p.add_argument("start", help="s or m:ss")
    p.add_argument("end", help="s, m:ss, or 'end'"); p.add_argument("--work", default="work")
    p.set_defaults(fn=cmd_skip)

    p = sp.add_parser("mark", help="record a verdict"); p.add_argument("id", help="candidate id, or N from the last board")
    p.add_argument("verdict", choices=list(session.VERDICTS)); p.add_argument("--note", default="")
    p.add_argument("--work", default="work"); p.set_defaults(fn=cmd_mark)

    p = sp.add_parser("cut", help="export a clip"); p.add_argument("src"); p.add_argument("out")
    p.add_argument("--start", type=float, required=True); p.add_argument("--dur", type=float, required=True)
    p.add_argument("--width", type=int, default=1080); p.add_argument("--out-fps", type=int, default=30)
    p.add_argument("--log", help="append 'clip src in out' to this TSV"); p.set_defaults(fn=cmd_cut)

    a = ap.parse_args(argv)
    require_ffmpeg()
    a.fn(a)


if __name__ == "__main__":
    main()
