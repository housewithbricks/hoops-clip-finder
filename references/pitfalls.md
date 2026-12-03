# Pitfalls (each one happened on a real edit)

## Finding the moment
- **Wrong file.** The person said "5:59 of 8969", but the screenshot of their player showed a 16:54 runtime, and that was 8968. Match the runtime with `probe` before searching.
- **Too narrow a search.** Timestamps are rounded and remembered loosely. Search ±10 s first, then ±30 s at 2 fps, before saying a play isn't there.
- **Full-frame sheets hide far-court players.** At 360 px per tile, a player at the far basket is about 15 px tall. Crop to the court band (`--crop 0,330,1080,600`) or tighter.
- **Two players in the same colour.** A sage or olive shirt passes a loose green range, and one recording had two bright-green players. Confirm a second feature (knee sleeve, shoes, hair) on every play.
- **The catch isn't the shot.** A clip cut around "13:56" ended at a missed layup. The make was a reset jumper 4 s later. Follow the ball until it's through the net or the possession clearly ends.
- **`candidates` false positives:** the orange rim, red or orange shirts, the wood floor near the camera, and teammates holding the ball. Its ranking only decides what to look at first.

## Footage
- **iPhone HLG or Dolby Vision HEVC.** Without tone-mapping, frames are washed out and colour ranges stop matching. Worse, mixing HDR clips into a render can promote the whole render to HDR. Cut everything to SDR first.
- **Rotation.** The sources are 1920x1080 with a -90° display matrix. Decode with `-noautorotate` plus an explicit transpose, then remux with `-display_rotation 0`. Otherwise the cut clip plays sideways or double-rotated.
- **ffmpeg inside shell loops** eats the loop's stdin. The script always passes `-nostdin`.

## Tracking
- **Shirt logos split the colour mask** into pieces, so the box shrinks to the chest and the head estimate drops. The tracker merges nearby pieces (two passes, growing by 0.6x the box size).
- **Far or occluded players drift** onto another blob. Seed on the clearest frame (`--seed-t`), and if the debug sheet shows a jump, switch to `keys`.
- **Head estimate:** `head ≈ shirt_top − 0.55 × shirt_h`. It holds for normal standing and running, and it's slightly high on a jump shot with the arms up. That's fine for a tag.

## Edit feedback
- "The ME is not always above my head": hand-placed keyframes drift. Drive the tag from per-frame tracks.
- "Some overlays don't need the background": use flat outlined text (`-webkit-text-stroke` + `paint-order: stroke fill`), not pills.
- "Don't need the ME on gameplay": tag the first game clip only.
- "Why do we replay a catch / it doesn't show the shot": every highlight and replay must contain the release and the ball reaching the rim.
- "The clips of me playing are what people want to see": include every verified play, and cut the talking to fit.
