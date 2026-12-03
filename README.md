# hoops-clip-finder

This is a Claude Code skill and CLI that finds **your** plays, or **anyone's** good plays, in long basketball recordings, then exports them as clean vertical clips.

It scans a whole game cheaply for two signals: the ball held above your jersey colour, and the ball flying above head height. It ranks the moments it finds, and Claude confirms each one by reading contact sheets. Confirmed plays are cut to upright SDR 1080x1920, with iPhone HDR tone-mapped and rotation fixed, ready for an editor or [HyperFrames](https://hyperframes.studio).

## Install

```bash
git clone <this repo> ~/projects/hoops-clip-finder
~/projects/hoops-clip-finder/install.sh                                   # links the skills into ~/.claude/skills
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
brew install ffmpeg                                                        # needs libx264
```

Then ask Claude: *"Find the clips of me scoring in these game videos. I'm in the green shirt with the black knee sleeve."* Or: *"Pull the best plays out of this game."*

You don't need timestamps. Claude shows a numbered gallery and asks which player is you. It then searches every file, pre-screens the candidates itself, and sends short preview clips back to you: *"Is this what you want?"* Your answers steer the next batch.

## Skills

| Skill | Job |
|---|---|
| `hoops-clip-finder` | the overall workflow: scan, rank, verify, export |
| `hoops-review-loop` | no timestamps: gallery → search all files → pre-screen → preview batches → learn from answers |
| `hoops-player-id` | build a player profile so same-colour teammates aren't mistaken for you |
| `hoops-find-timestamp` | search protocol for "around 9:30 in the second video" |
| `hoops-verify-play` | five-fact check before anything is cut or called a bucket |

## CLI

```
python3 scripts/hoops.py probe       video facts: size, duration, rotation, HDR
python3 scripts/hoops.py pick-color  HSV range from a pixel on the player's shirt
python3 scripts/hoops.py scan        per-frame jersey and ball blobs for a whole video
python3 scripts/hoops.py candidates  ranked moments: --mode mine (your jersey) | any (shots in the air)
python3 scripts/hoops.py sheet       contact sheet of a window, crop + pixel grid
python3 scripts/hoops.py cut         export an upright SDR clip
python3 scripts/hoops.py profile     save who the player is (colour, features, reference crop)
python3 scripts/hoops.py verify      evidence pack for one play: context, release, ball-to-rim

# session over whole recordings (no timestamps; state lives in --work)
python3 scripts/hoops.py who         numbered gallery of everyone in the colour -> "which one is you?"
python3 scripts/hoops.py search      scan every file once (cached), rank candidates from several detectors
python3 scripts/hoops.py review      next batch: preview clips, pre-screen strips, numbered board
python3 scripts/hoops.py mark        verdict by board number: yes / no / not-me / maybe
python3 scripts/hoops.py skip        hide a stretch (warm-ups, breaks) from later batches
```

## Examples

No timestamps:

```bash
python3 scripts/hoops.py who game1.MOV game2.MOV --color green --work work         # show work/who.jpg, ask which number
python3 scripts/hoops.py profile work/me.profile.json --who 2 --work work --features "black knee sleeve"
python3 scripts/hoops.py search game1.MOV game2.MOV --profile work/me.profile.json --work work
python3 scripts/hoops.py review --work work --batch 8                                # read strips, send keepers' clips
python3 scripts/hoops.py mark 3 yes --work work; python3 scripts/hoops.py skip game2 0 2:00 --work work
```

With a timestamp:

```bash
python3 scripts/hoops.py scan game.MOV work/game.json --color green
python3 scripts/hoops.py candidates work/game.json --mode mine --top 20
python3 scripts/hoops.py sheet game.MOV work/check.jpg --start 561 --dur 4 --fps 4 --crop 0,500,700,600 --grid
python3 scripts/hoops.py cut game.MOV clips/jumper.mp4 --start 560.8 --dur 4.6 --log clips/cuts.tsv
```

## Tests

```bash
python3 -m unittest discover -s tests     # builds a synthetic clip with ffmpeg; no footage needed
```

## Limits

- Colour-based: a white, grey or black kit can't be singled out, so use `--mode any` and look.
- Candidates are shot-like moments, not confirmed makes. Every play is confirmed by eye before export.
- HDR tone-mapping uses VideoToolbox on macOS, or zscale+tonemap elsewhere. Without either, colours come out washed out.

See [skills/hoops-clip-finder/SKILL.md](skills/hoops-clip-finder/SKILL.md) for the full workflow and [references/pitfalls.md](references/pitfalls.md) for what goes wrong.
