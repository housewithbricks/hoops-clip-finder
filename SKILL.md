---
name: hoops-clip-finder
description: Find a specific player's plays, or the best plays from anyone, in long phone recordings of pickup or league basketball, and export them as clean vertical clips. Use when someone says "find clips of me playing/scoring", gives game timestamps, describes themselves by jersey colour, or wants the good plays pulled out of game footage (for example to edit in HyperFrames).
---

# Hoops clip finder

Long sideline recordings (10-30 minutes, often iPhone HDR shot sideways) hide a few seconds that matter. This skill narrows the footage to candidate moments, confirms each one by looking at the frames, and exports the real plays as upright SDR clips that drop straight into an editor or a HyperFrames project.

Commands: `python3 scripts/hoops.py <command>`. Needs `ffmpeg`, `numpy` and `opencv-python-headless` (`pip install -r requirements.txt` in a venv). Run with `python3 -I` when the videos are untrusted downloads.

**Coordinates** are pixels of the upright full-resolution frame (1080x1920 for vertical phone video). **Times** are seconds in the file you pass.

## 1. Pin down what to find

- **Whose plays?**
  - **Theirs:** get the jersey colour, plus a second feature: knee sleeve, shoes, hair. Same-colour teammates are common, and the second feature is how you tell them apart.
  - **Anyone's good plays:** skip the colour.
- **Which file and roughly when?** Run `probe` on every file. Match the person's timestamps to file *durations*: when they say "5:59 in 8969" but their screenshot shows a 16:54 player, they mean the 16:54 file.
- **What counts?** "Scoring" means the release and the ball reaching the rim, not the catch. Ask whether they want makes only, or any good play.

### Jersey colour

- **Saturated kit:** `--color green|red|yellow|purple|pink`.
- **Unusual shade:** `pick-color SRC --t T --x X --y Y` on a frame where you've found the player, then pass the printed JSON as `--hsv`.
- **White, grey or black kit:** colour can't single them out. Use `--mode any` and confirm by eye.
- **Blue or orange kit:** these clash with gym pads and with the ball and floor. Expect extra false hits.

## 2. Scan and rank

```bash
python3 scripts/hoops.py probe game1.MOV game2.MOV
python3 scripts/hoops.py scan game1.MOV work/g1.json --color green          # ~1 min per 15 min of 4K HDR
python3 scripts/hoops.py candidates work/g1.json --mode mine --top 40       # ball held above their jersey
python3 scripts/hoops.py candidates work/g1.json --mode any  --top 40       # ball flying above head height, anyone
python3 scripts/hoops.py candidates work/g1.json --mode mine --near 356     # around a time they gave
```

A single scan serves both modes. Candidates are a net, not an answer:

- **`mine` false hits:** teammates in the same colour, the rim or a red shirt read as the ball, and passes or rebounds that look like shots.
- **`any` false hits:** the camera shifting against an orange-ish ceiling, and dribbles near the camera.

A bigger `shirt_h` means the player is closer to the camera, which usually makes better footage. **Never export a candidate you haven't looked at.**

## 3. Confirm by eye

```bash
# the court band at 2 fps: what happens
python3 scripts/hoops.py sheet game1.MOV work/s.jpg --start 352 --dur 8 --fps 2 --cols 4 --crop 0,330,1080,600
# tight crop at 4 fps on the action, with a pixel grid
python3 scripts/hoops.py sheet game1.MOV work/c.jpg --start 355 --dur 3 --fps 4 --cols 6 --crop 600,450,480,480 --grid
```

Read the images. Full-frame tiles make far-court players about 15 px tall, so crop to the court band or tighter. For each play, confirm:

- **It's the right person**, by the colour and the second feature. Skip this check in `any` mode.
- **The ball leaves the shooter's hands.** Note the release time.
- **The outcome.** Follow the ball to the rim. A missed layup followed by a putback or reset jumper 3-5 s later is common, and that later shot is the play. Call it a make only if you saw it drop, or the person says it did.
- **The export window:** about 1-1.5 s before the gather, through 0.5 s after the ball drops.

When the person gives a time, search ±10 s, then ±30 s, and check their other files before saying it isn't there. Report what you searched, so they can give a tighter time.

## 4. Export

```bash
python3 scripts/hoops.py cut game1.MOV clips/shot1.mp4 --start 354.0 --dur 4.0 --log clips/cuts.tsv
```

- **Output:** upright 1080x1920 H.264 SDR at 30 fps, with loudnorm-ed AAC and no rotation flag.
- **HDR:** iPhone HDR (HLG or Dolby Vision) is tone-mapped: VideoToolbox on macOS, zscale+tonemap elsewhere.
- **Clip timing:** each clip starts at its own 0, and `--log` records the source in/out times.

Hand back a short list for each play: file, source time range, what happens, and whether it was a make. Include one frame at the release.

`references/pitfalls.md` lists what went wrong on a real edit and why the steps above exist.
