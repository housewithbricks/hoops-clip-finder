"""Video IO: probing, HDR-safe upright decoding, clip cutting, colour masks."""
import json, os, shutil, subprocess, sys

import numpy as np
import cv2

# OpenCV HSV: H 0-180, S 0-255, V 0-255. Each preset is a list of (lo, hi) ranges.
PRESETS = {
    "green":  [[[40, 70, 60], [85, 255, 255]]],
    "red":    [[[0, 120, 70], [8, 255, 255]], [[170, 120, 70], [180, 255, 255]]],
    "yellow": [[[20, 110, 110], [34, 255, 255]]],
    "blue":   [[[95, 90, 50], [128, 255, 255]]],    # clashes with blue gym walls/pads
    "purple": [[[130, 60, 50], [158, 255, 255]]],
    "pink":   [[[158, 60, 110], [172, 255, 255]]],
    "orange": [[[9, 140, 120], [20, 255, 255]]],    # clashes with the ball and wood floors
}
BALL = [[[3, 120, 90], [18, 255, 255]]]


def require_ffmpeg():
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} not found on PATH (brew install ffmpeg)")


def ffprobe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,color_transfer:stream_side_data=rotation:format=duration",
         "-of", "json", path], capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    st = j["streams"][0]
    rot = 0
    for sd in st.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    w, h = st["width"], st["height"]
    upright = (h, w) if rot in (90, -90, 270, -270) else (w, h)
    tr = st.get("color_transfer", "") or ""
    return {"width": w, "height": h, "rotation": rot, "upright": upright, "transfer": tr,
            "duration": float(j["format"]["duration"]), "hdr": tr in ("smpte2084", "arib-std-b67")}


_FILTERS = None


def has_filter(name):
    global _FILTERS
    if _FILTERS is None:
        _FILTERS = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return f" {name} " in _FILTERS


def _rot_filter(rot):
    return {-90: "transpose=clock", 270: "transpose=clock", 90: "transpose=cclock",
            -270: "transpose=cclock", 180: "hflip,vflip", -180: "hflip,vflip"}.get(rot, "")


def decode_args(path, out_w, start=None, dur=None, fps=None, info=None):
    """ffmpeg input args + filter chain producing upright SDR frames `out_w` wide."""
    info = info or ffprobe(path)
    uw, uh = info["upright"]
    out_h = int(round(uh * out_w / uw / 2)) * 2
    rot = info["rotation"]
    sw, sh = (out_h, out_w) if rot in (90, -90, 270, -270) else (out_w, out_h)  # pre-rotation size
    pre = ["-nostdin", "-v", "error", "-noautorotate"]
    chain = [f"fps={fps}"] if fps else []
    if info["hdr"] and sys.platform == "darwin" and has_filter("scale_vt"):
        pre += ["-hwaccel", "videotoolbox", "-hwaccel_output_format", "videotoolbox_vld"]
        chain += [f"scale_vt=w={sw}:h={sh}:color_matrix=bt709:color_primaries=bt709:color_transfer=bt709",
                  "hwdownload", "format=p010le", "format=yuv420p"]
    elif info["hdr"] and has_filter("zscale") and has_filter("tonemap"):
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
    """Yield upright SDR BGR uint8 frames."""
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


def has_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return bool(out.strip())


def cut(src, out, start, dur, width=1080, out_fps=30):
    """Cut [start, start+dur) to upright SDR H.264 + AAC, no rotation flag."""
    info = ffprobe(src)
    start = max(0.0, start)
    inp, chain, _ = decode_args(src, width, start=start, dur=dur, info=info)
    tmp = out + ".tmp.mp4"
    audio = (["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-af", "loudnorm=I=-24:TP=-3"]
             if has_audio(src) else [])
    cmd = (["ffmpeg", "-y"] + inp + ["-map", "0:v:0", "-map_metadata", "-1",
           "-vf", ",".join(chain + [f"fps={out_fps}"]),
           "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
           + audio + ["-movflags", "+faststart", tmp])
    subprocess.run(cmd, check=True)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-display_rotation", "0", "-i", tmp,
                    "-c", "copy", "-movflags", "+faststart", out], check=True)
    os.remove(tmp)
    return start


def mask(hsv, ranges):
    m = None
    for lo, hi in ranges:
        r = cv2.inRange(hsv, tuple(int(v) for v in lo), tuple(int(v) for v in hi))
        m = r if m is None else cv2.bitwise_or(m, r)
    return m


def resolve_colour(color=None, hsv=None):
    if hsv:
        return json.loads(hsv) if isinstance(hsv, str) else hsv
    color = color or "green"
    if color not in PRESETS:
        sys.exit(f"unknown colour {color!r}; use one of {sorted(PRESETS)} or an HSV range from pick-color")
    return PRESETS[color]


def fmt_t(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"
