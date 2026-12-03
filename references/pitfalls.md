# Pitfalls (each one happened on a real search)

## Finding the moment
- **Wrong file.** The person said "5:59 of 8969", but the screenshot of their player showed a 16:54 runtime, and that was 8968. Match runtimes with `probe` before searching.
- **Too narrow a search.** Timestamps are rounded and remembered loosely. Search ±10 s first, then ±30 s at 2 fps, before saying a play isn't there.
- **Full-frame sheets hide far-court players.** At 360 px per tile, a player at the far basket is about 15 px tall. Crop to the court band (`--crop 0,330,1080,600`) or tighter.
- **Two players in the same colour.** A sage or olive shirt passes a loose green range, and one recording had two bright-green players. Confirm a second feature (knee sleeve, shoes, hair) on every play.
- **The catch isn't the shot.** A clip cut around "13:56" ended at a missed layup. The make was a reset jumper 4 s later. Follow the ball until it's through the net or the possession clearly ends.
- **`--mode mine` false hits:** the orange rim, red or orange shirts, and teammates holding the ball.
- **`--mode any` false hits:** camera shake against a tan or orange ceiling (the static-blob filter only catches orange that never moves), and dribbles near the camera. Use the ranking to decide what to look at first, never as a verdict.

## Footage
- **iPhone HLG or Dolby Vision HEVC.** Without tone-mapping, frames come out washed out and colour ranges stop matching. Mixing HDR clips into an edit can also promote the whole render to HDR. `cut` always exports SDR.
- **Rotation.** Sources are often 1920x1080 with a -90° display matrix. The tools decode with `-noautorotate` plus an explicit transpose, then strip the matrix (`-display_rotation 0`). Otherwise clips play sideways or double-rotated.
- **ffmpeg inside shell loops** eats the loop's stdin. The tools always pass `-nostdin`.

## What people wanted from the clips
- Gameplay over talking: give the plays the most screen time.
- Every clip and every replay contains the release and the ball reaching the rim, never just the catch.
