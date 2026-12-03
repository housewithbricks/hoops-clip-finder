---
name: hoops-clip-finder
description: Find one player's plays (shots, drives, rebounds) in long phone recordings of pickup or league basketball, cut them as clean vertical clips, and track the player for camera-follow and "ME" tags. Use when someone says "find clips of me playing/scoring", gives game timestamps, describes themselves by jersey colour, or wants a highlight reel or TikTok from game footage.
---

# Hoops clip finder

Long sideline recordings (10-30 min each, often iPhone HDR shot sideways) hide a few seconds of the one player who matters. This skill finds those seconds, proves them by eye, cuts them cleanly and tracks the player so an edit can follow them.

Everything runs through one CLI: `python3 scripts/hoops.py <command>`. It needs `ffmpeg`, `numpy` and `opencv-python-headless` (`pip install -r requirements.txt`, in a venv). Run it with `python3 -I` when the videos are untrusted downloads.

**Coordinates** are pixels of the upright full-resolution frame (1080x1920 for vertical phone video). **Times** are seconds in the file you pass. Cut clips start at their own 0, so write down each clip's source `t0` (`cut --log` does this).

## 1. Identify the player

Ask, or confirm from the footage:

- **Jersey colour**, plus one more distinguishing feature: a knee sleeve, shoes, hair, a headband. Two players often wear the same colour, and the second feature is how you tell them apart.
- **Which file and roughly when.** Run `probe` on every file. When someone says "5:59 in 8969" but their screenshot shows a 16:54 player, it's the 16:54 file, whatever name they said. Match durations, not names.
- **What counts as a play.** "Scoring" means the shot: the release and the ball reaching the rim. The catch alone doesn't count. Ask whether they want only makes or any good play.

Get the colour range:

- **Saturated kit** (green, red, yellow, purple, pink): start with `--color <preset>`.
- **Unusual shade:** run `pick-color SRC --t T --x X --y Y` on a frame where you have found them, and pass the printed JSON as `--hsv`.
- **White, grey or black kit:** colour tracking won't work. Skip `scan` and `track`, find the moments with `sheet` from the person's timestamps, and place them by hand with `keys`.
- **Blue or orange kit:** these clash with blue gym pads and with the ball and wood floor. Use `pick-color` to narrow the range, and expect false hits.

## 2. Find candidate moments

```bash
python3 scripts/hoops.py probe game1.MOV game2.MOV
python3 scripts/hoops.py scan game1.MOV work/scan1.json --color green   # ~1 min per 15 min of 4K HDR
python3 scripts/hoops.py candidates work/scan1.json --top 40            # ranked "ball held above jersey" moments
python3 scripts/hoops.py candidates work/scan1.json --near 356          # around a timestamp the person gave
```

`candidates` is a coarse net with many false hits:

- teammates in the same colour
- the rim or a red shirt standing in for the ball
- passes and rebounds that look like shots

Its value is in narrowing 20 minutes down to a few dozen moments. Larger `shirt_h` means the player is closer to the camera, which usually makes better footage. **Never use a candidate you haven't looked at.**

## 3. Confirm by eye (the step that matters)

```bash
# whole-court band at 2 fps to see what happens
python3 scripts/hoops.py sheet game1.MOV work/s.jpg --start 352 --dur 8 --fps 2 --cols 4 --crop 0,330,1080,600
# tight crop at 4 fps on the action, with a pixel grid for reading positions
python3 scripts/hoops.py sheet game1.MOV work/c.jpg --start 355 --dur 3 --fps 4 --cols 6 --crop 600,450,480,480 --grid
```

Read the images. Full-frame tiles are too small to recognise a far-court player, so always crop to the court band or to the action. For each play, confirm:

- **It's the right person:** the colour and the second feature, not just "a green shirt".
- **The ball leaves their hands:** note the release time.
- **The outcome:** follow the ball to the rim. A layup that comes back down, then a putback or a reset jumper, is common. The make might be 3-5 s after the moment the person named. Only label something a bucket when you saw the ball go through, or when the person says it did.
- **The window to cut:** about 1-1.5 s before the catch or gather, through 0.5 s after the ball drops.

When the person gives a timestamp, search at least ±10 s around it, and check the other file before reporting that it isn't there. People round timestamps, and they misname files.

## 4. Cut

```bash
python3 scripts/hoops.py cut game1.MOV clips/shot1.mp4 --start 352.5 --dur 5.5 --log clips/cuts.tsv
```

The output is upright 1080x1920 H.264 SDR at 30 fps, with loudnorm-ed AAC and no rotation flag. Cut 0.5-1 s of handle on each side, then trim in the edit with a media offset.

Footage notes:

- **iPhone HDR** (HLG or PQ HEVC, often 10-bit Dolby Vision) is tone-mapped to SDR: by VideoToolbox `scale_vt` on macOS, by zscale+tonemap elsewhere. A naive conversion looks washed out. An untouched HDR clip can push the whole render into HDR.
- **Phone clips shot sideways** carry a -90° display matrix. `cut` decodes with `-noautorotate`, transposes explicitly, and then strips the matrix. Otherwise players rotate the clip a second time.

## 5. Track the player in each cut clip

```bash
python3 scripts/hoops.py track clips/shot1.mp4 clips/shot1.track.json --color green \
  --x 893 --y 786 --seed-t 3.75 --debug work/shot1.dbg.jpg
```

- `--x/--y` is a point on the shirt at `--seed-t`. Read it off a `sheet --grid` crop.
- Pick the seed frame where the player is clearest, and the tracker runs both forward and backward from it.
- **Always open the debug sheet.** The red box should be on the player's shirt and the magenta dot on their head.

The tracker fails when the player is far away, behind someone, or next to a same-colour teammate. When it does, place keyframes by hand from `sheet --grid` crops, every 0.5 s and at every direction change:

```bash
python3 scripts/hoops.py keys clips/shot1.mp4 clips/shot1.track.json \
  --keys "0.5:454:854,1.5:729:849,2.5:791:851,3.0:843:833,4.0:891:818" --debug work/k.jpg
```

Each key is `t:x:head_y`.

## 6. Use the tracks in the edit

```bash
python3 scripts/hoops.py camkeys clips/shot1.track.json --at 35.2 --dur 3.2 --media-start 1.8 --zoom 2.2 --out work/shot1.cam.json
```

This outputs `[T, camX, camY, tagX, tagY]` keyframes on the edit's timeline:

- The camera is smoothed (σ≈8 frames) so the follow doesn't jitter.
- The tag stays on the player's head.
- Add `--playback-rate` for slow-motion replays.

`references/hyperframes-follow.md` has the HyperFrames zoom-and-pan wrapper and the "ME" tag that consume these keys.

## Editing lessons from real feedback

- **Gameplay is what viewers want.** Give it the most screen time. When the edit runs long, trim the talking.
- **Show the whole shot:** the gather, the release, the ball in flight, and the ball at the rim. A replay goes on the shot, never on the catch.
- **Label one shot per clip**, with a flat-text counter ("BUCKET 3/5") in the top band, outlined, with no background box.
- **Use the "ME" tag once**, on the first game clip, to introduce the player. Drop it on the rest unless asked.
- **Zoom by distance:** around 1.5x when the player is near the camera, and 2-2.3x when they're at the far basket. Clamp the pan so the frame edge never shows.
- **Show each verified moment before the final render:** one frame at the release and one at the rim. Report what you couldn't find and the windows you searched, so the person can give a tighter time.

See `references/pitfalls.md` for the failure modes behind these rules.
