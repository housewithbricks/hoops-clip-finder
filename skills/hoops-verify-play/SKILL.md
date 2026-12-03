---
name: hoops-verify-play
description: Confirm a candidate basketball play frame by frame before it is clipped or labeled - right player, real release, ball to the rim, make or miss, and the best in/out window. Use for every candidate from hoops-clip-finder or a rough timestamp, and before calling anything a "bucket".
---

# Verify a play

A candidate is a guess. A verified play has evidence for five facts. In a real session, a "scoring" clip turned out to show only the catch and a missed layup; the actual make was a reset jumper 4 s later. This checklist catches that.

## Build the evidence pack

```bash
python3 scripts/hoops.py verify game.MOV work/verify/p1 --t 839.9 --x 60 --y 870 --follow 4
```

- `--t` is the approximate release time, and `--x/--y` is the shooter's shirt position. Take both from `candidates` or a `--grid` sheet.
- **`1-context.jpg`:** the court around the play, ±3 s at 2 fps.
- **`2-release.jpg`:** a close-up of the shooter, from 1 s before the release to 2 s after, at 6 fps, with a pixel grid.
- **`3-follow.jpg`:** the ball's path to the rim and what happens next, at 4 fps.

Read all three images. If a sheet doesn't show what you need (the rim is out of the crop, the player is too small), re-run `sheet` with a better `--crop` rather than guessing.

## The five facts

Write these down for each play:

| Fact | What counts as evidence |
|---|---|
| **Player** | The profile colour **and** a second feature (sleeve, shoes, hair), seen in the release frames or in continuous frames from one where it's visible |
| **Release** | The frame where the ball leaves their hands. A catch, a pass, a pump fake or a dribble isn't a release |
| **Rim** | The frame where the ball reaches the rim or backboard |
| **Outcome** | `make`: you see it drop through, or the defence takes it out of bounds. `miss`: rebound or carom. `unclear`: blocked view. Follow up to 5 s, because putbacks and reset shots happen |
| **Window** | In ≈ 1-1.5 s before the gather. Out ≈ 0.5 s after the ball drops |

## Rules

- **Label only what you saw.** Call a play a "bucket" or "make" only with `make` evidence, or when the person says it went in. Otherwise call it a shot.
- **When the first attempt misses**, keep following. The play the person remembers is often the second shot.
- **A replay or highlight must contain the release and the rim,** never just the catch.
- **Record each verdict** in `work/plays.tsv`: `file`, `release_t`, `rim_t`, `outcome`, `in`, `out`, `notes`. Cut from that file with `scripts/hoops.py cut`.
- **Show the person one frame at the release** for each play you hand back, so they can catch a wrong player or play early.
