---
name: hoops-player-id
description: Pin down exactly who "me" is in basketball footage before searching for their plays. Saves a player profile (jersey colour range, second identifying features, reference crop) so same-colour teammates aren't mistaken for them. Use at the start of any "find clips of me" request, or when a found clip might be the wrong player.
---

# Identify the player

Every wrong clip in a highlight search starts with "a green shirt" standing in for "me". Build a profile once, then check each play against it.

## Steps

1. **Ask for two identifiers, not one:** the jersey colour, plus something a teammate in the same colour won't have, such as a knee sleeve (which knee), shoe colour, hair, a headband, or shorts colour. If they only give the colour, ask for the second one.
2. **Find one clear frame of them.** Use a time they gave, or the start of the video. A player walking near the camera is ideal. Use `sheet` with `--crop` and `--grid` to read their shirt's pixel position.
   ```bash
   python3 scripts/hoops.py sheet game.MOV work/find-me.jpg --start 1296 --dur 4 --fps 2 --cols 4 --crop 0,500,1080,700 --grid
   ```
3. **Save the profile** from a point on the shirt: the chest, away from logos.
   ```bash
   python3 scripts/hoops.py profile game.MOV work/me.profile.json --t 1297 --x 216 --y 830 \
     --name me --features "black knee sleeve on left knee, white shoes, dark hair"
   ```
   This writes the HSV range and a reference crop (`work/me.profile.ref.jpg`). Open the crop: it should show only them. Show it to the person once to confirm ("is this you?").
4. **Use it for every scan:** `scan ... --profile work/me.profile.json`.
5. **Check for look-alikes.** Run a `sheet` of the court band at a few points in the game and count the players in their colour. If there's more than one, write down how each look-alike differs (for example, "olive shirt, no sleeve") in `features`, and check every candidate against it.

## Gotchas

- **The same shirt varies by lighting and file.** Under one camera position it can look sage, under another bright green. Build a profile per file when the camera moved or the light changed.
- **Low saturation** (white, grey or black kit) triggers a warning, because colour won't separate the player. Lean on the second features and on `--mode any` candidates.
- **Never accept a play on colour alone.** In the release frames, confirm the second feature, or clear continuity from a frame where it's visible.
