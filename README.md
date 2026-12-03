# hoops-clip-finder

This is a Claude Code skill that finds one player's plays in long basketball recordings. It ranks candidate moments by jersey colour and ball position, confirms them through contact sheets that Claude reads, cuts upright SDR clips, and tracks the player for camera-follow and name-tag overlays in a [HyperFrames](https://hyperframes.studio) edit.

## Install

```bash
git clone <this repo> ~/projects/hoops-clip-finder
ln -s ~/projects/hoops-clip-finder ~/.claude/skills/hoops-clip-finder
python3 -m venv ~/.venvs/hoops && ~/.venvs/hoops/bin/pip install -r ~/projects/hoops-clip-finder/requirements.txt
brew install ffmpeg   # or your platform's ffmpeg build (needs libx264)
```

Then ask Claude something like: *"Find the clips of me scoring in these game videos. I'm in the green shirt with the black knee sleeve."*

## CLI

```
scripts/hoops.py probe       size, duration, rotation, HDR transfer
scripts/hoops.py pick-color  HSV range from a pixel on the player's shirt
scripts/hoops.py scan        per-frame jersey and ball blobs for a whole video
scripts/hoops.py candidates  ranked "ball held above jersey" moments
scripts/hoops.py sheet       contact sheet of a window, optional crop + pixel grid
scripts/hoops.py cut         upright SDR 1080x1920 clip (tone-maps iPhone HDR)
scripts/hoops.py track       follow the jersey through a clip (+ debug sheet)
scripts/hoops.py keys        track from hand-placed keyframes
scripts/hoops.py camkeys     camera-follow + tag keyframes for a timeline
```

See [SKILL.md](SKILL.md) for the workflow, [references/hyperframes-follow.md](references/hyperframes-follow.md) for the edit side, and [references/pitfalls.md](references/pitfalls.md) for what goes wrong.

## Limits

- Colour-based: white, grey or black kits need hand-placed `keys`.
- `candidates` finds shot-like poses, not makes. A person (or Claude reading the sheets) confirms every play.
- HDR tone-mapping uses VideoToolbox on macOS, or zscale+tonemap elsewhere. Without either, colours come out washed out.
