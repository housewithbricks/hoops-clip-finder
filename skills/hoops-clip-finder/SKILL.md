---
name: hoops-clip-finder
description: Find a specific player's plays, or the best plays from anyone, in long phone recordings of pickup or league basketball, and export them as clean vertical clips. Use when someone says "find clips of me playing/scoring", gives game timestamps, describes themselves by jersey colour, or wants the good plays pulled out of game footage (for example to edit in HyperFrames).
---

# Hoops clip finder

Long sideline recordings (10-30 minutes, often iPhone HDR shot sideways) hide a few seconds that matter. This skill narrows the footage to candidate moments, confirms each one by looking at the frames, and exports the real plays as upright SDR clips that drop straight into an editor or a HyperFrames project.

Commands: `python3 scripts/hoops.py <command>`. Needs `ffmpeg`, `numpy` and `opencv-python-headless` (`pip install -r requirements.txt` in a venv). Run with `python3 -I` when the videos are untrusted downloads.

**Coordinates** are pixels of the upright full-resolution frame (1080x1920 for vertical phone video). **Times** are seconds in the file you pass.

## Companion skills (use them; they are where accuracy comes from)

- **`hoops-review-loop`:** the default when the person gives no timestamps ("find clips of me, I'm in green"). Gallery, search everything, pre-screen, send previews, ask, refine.
- **`hoops-player-id`:** build a player profile (colour, second features, reference crop) before searching for someone's plays.
- **`hoops-find-timestamp`:** the search protocol when the person gives a rough time or a screenshot.
- **`hoops-verify-play`:** the five-fact check (player, release, rim, outcome, window) for every candidate, before cutting or labeling.

## 1. Pin down what to find

- **Whose plays?**
  - **Theirs:** run `hoops-player-id`, then scan with `--profile`.
  - **Anyone's good plays:** skip the profile and use `--mode any`.
- **Which file and when?** If the person gave a time, follow `hoops-find-timestamp`.
- **What counts?** "Scoring" means the release and the ball reaching the rim, not the catch. Ask whether they want makes only, or any good play.

## 2. Scan and rank

```bash
python3 scripts/hoops.py probe game1.MOV game2.MOV
python3 scripts/hoops.py scan game1.MOV work/g1.json --profile work/me.profile.json   # or --color green; ~1 min per 15 min of 4K HDR
python3 scripts/hoops.py candidates work/g1.json --mode mine --top 40       # ball held above their jersey
python3 scripts/hoops.py candidates work/g1.json --mode any  --top 40       # ball flying above head height, anyone
python3 scripts/hoops.py candidates work/g1.json --mode mine --near 356     # around a time they gave
```

A single scan serves both modes. Candidates are a net, not an answer:

- **`mine` false hits:** teammates in the same colour, the rim or a red shirt read as the ball, and passes or rebounds that look like shots.
- **`any` false hits:** the camera shifting against an orange-ish ceiling, and dribbles near the camera.

A bigger `shirt_h` means the player is closer to the camera, which usually makes better footage. **Never export a candidate you haven't looked at.**

## 3. Verify every candidate

Follow `hoops-verify-play` for each candidate worth keeping:

```bash
python3 scripts/hoops.py verify game1.MOV work/verify/p1 --t 563.5 --x 390 --y 820
```

This writes three sheets (context, release close-up, ball-to-rim follow). Use them to record the player, the release time, the rim time, the outcome and the in/out window in `work/plays.tsv`. For anything the pack doesn't show clearly, use `sheet --crop ... --grid`.

## 4. Export

```bash
python3 scripts/hoops.py cut game1.MOV clips/shot1.mp4 --start 354.0 --dur 4.0 --log clips/cuts.tsv
```

- **Output:** upright 1080x1920 H.264 SDR at 30 fps, with loudnorm-ed AAC and no rotation flag.
- **HDR:** iPhone HDR (HLG or Dolby Vision) is tone-mapped: VideoToolbox on macOS, zscale+tonemap elsewhere.
- **Clip timing:** each clip starts at its own 0, and `--log` records the source in/out times.

Hand back a short list for each play: file, source time range, what happens, and whether it was a make. Include one frame at the release.

`references/pitfalls.md` lists what went wrong on a real edit and why the steps above exist.
