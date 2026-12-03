---
name: hoops-find-timestamp
description: Locate a play from a person's rough description ("around 9:30 in the second video", "at 14 I'm shooting") in long basketball recordings, using a fixed search protocol so plays aren't missed or misplaced. Use whenever someone gives a timestamp or a screenshot of a player, or says a clip "should be around" some time.
---

# Find a play from a rough timestamp

People round their timestamps, misremember them, and mix up file names. A play they're sure exists was missed twice in a real session because of a narrow search and the wrong file. Follow this protocol in order, and don't skip steps.

## 1. Match the file by duration, not by name

```bash
python3 scripts/hoops.py probe *.MOV
```

- **Screenshot of a player:** its total runtime (for example 16:54) identifies the file. When the name they said and the runtime disagree, trust the runtime and say so.
- **Several files and a timestamp longer than some of them:** this rules those files out.

## 2. Wide pass: ±10 s around the time, court band, 2 fps

```bash
python3 scripts/hoops.py sheet game.MOV work/w1.jpg --start $((T-10)) --dur 20 --fps 2 --cols 5 --crop 0,330,1080,600
```

Look for their profile colour (see `hoops-player-id`) and the action they described: shooting, a drive, a block. Note every frame where the player has the ball.

## 3. If it's not there: widen before giving up

1. **±30 s** at 2 fps.
2. **Scan the file:** `scan` + `candidates --near T`, then look at the closest 5-10 candidates.
3. **Check the other recordings** at the same timestamp. The person may have mixed them up.

## 4. Zoom in on the hit

When you see something, re-sheet a 3 s window at 4-6 fps with a tight `--crop` and `--grid` around the player. Then hand it to `hoops-verify-play`.

## 5. Report precisely

For each requested time, report one of:
- **found:** file, exact window (e.g. `8968 13:58.5-14:01.7`) and what happens there.
- **not found:** the windows you searched, in which files, and what you saw instead (e.g. "5:30-6:35: an olive-shirt player shoots at 5:56; you catch and dribble out at 6:24"). Ask for a tighter time, or for a screenshot of their player showing the time.

Never quietly substitute a different play for the one they asked about.
