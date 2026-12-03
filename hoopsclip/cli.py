"""hoops - find your plays (or anyone's good plays) in long basketball recordings.

  probe       size, duration, rotation and HDR transfer of each video
  pick-color  sample a jersey colour at a pixel; prints an HSV range for --hsv
  scan        decode a whole video at low fps; store jersey and ball blobs per frame
  candidates  rank moments to look at:
                --mode mine  ball held above the chosen jersey (your shots/gathers)
                --mode any   ball flying above head height (anyone's shots)
  sheet       contact sheet of a window, full frame or a crop, optional pixel grid
  cut         export a moment as an upright SDR 1080x1920 clip (tone-maps iPhone HDR)

Coordinates are pixels of the upright full-resolution frame. Times are seconds in the file.
"""
import argparse, json, os, sys

from . import find
from .video import cut, ffprobe, fmt_t, require_ffmpeg, resolve_colour


def _colour(a):
    return resolve_colour(getattr(a, "color", None), getattr(a, "hsv", None))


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
    json.dump(d, open(a.out, "w"))
    print(f"{a.src}: {len(d['rows'])} frames scanned -> {a.out}")


def cmd_candidates(a):
    d = json.load(open(a.scan))
    if a.mode == "mine":
        rows = find.candidates(d, min_area=a.min_area, top=a.top, near=a.near)
    else:
        rows = find.shots_in_air(d, top=a.top, near=a.near)
    find.print_candidates(rows)
    if a.out:
        json.dump(rows, open(a.out, "w"), indent=1)


def cmd_sheet(a):
    crop = [int(v) for v in a.crop.split(",")] if a.crop else None
    n = find.sheet(a.src, a.out, a.start, a.dur, a.fps, a.cols, crop, a.tile, a.grid)
    print(f"{n} frames -> {a.out}")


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

    p = sp.add_parser("cut", help="export a clip"); p.add_argument("src"); p.add_argument("out")
    p.add_argument("--start", type=float, required=True); p.add_argument("--dur", type=float, required=True)
    p.add_argument("--width", type=int, default=1080); p.add_argument("--out-fps", type=int, default=30)
    p.add_argument("--log", help="append 'clip src in out' to this TSV"); p.set_defaults(fn=cmd_cut)

    a = ap.parse_args(argv)
    require_ffmpeg()
    a.fn(a)


if __name__ == "__main__":
    main()
