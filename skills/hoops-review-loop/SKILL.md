---
name: hoops-review-loop
description: Find someone's plays in long basketball recordings when they give no timestamps - just "I'm in the green shirt" or a few facts about themselves. Search every file end to end, pre-screen candidates, send short previews, ask "is this what you want?", learn from the answers, and repeat until they have their clips. Use whenever a person wants clips of themselves or good plays but doesn't know (or doesn't give) when they happen.
---

# Review loop: find plays with no timestamps

The person tells you a little about themselves and hands over long recordings. You search all of it, show them what you found in small batches, and let their answers steer the next batch. **Never ask for timestamps.** If they offer one, use it (`hoops-find-timestamp`), but don't make them work for you.

Commands: `python3 scripts/hoops.py <command> --work WORK` (one work directory per person; all state lives there and survives between turns). Run with `python3 -I`.

## 1. Intake: ask only what you can't see

Ask at most these, in one message (AskUserQuestion when available), skipping anything they already said:

- **What are you wearing?** Jersey colour plus one more thing: shoes, sleeve, headband, hair, build.
- **What do you want?** Your makes only / any shot of yours / your best moments (drives, blocks, assists) / anyone's best plays.
- **Which files?** Default: every video they gave you or the most recent set.

A white, grey or black kit can't be singled out by colour: say so and offer `--mode any` plus manual review.

## 2. Who are you? (gallery, not timestamps)

```bash
python3 scripts/hoops.py who game1.MOV game2.MOV --color green --work WORK
```

Read `WORK/who.jpg` yourself first, then show it to the person (embed the absolute path as an image) and ask **"Which number is you?"** Offer "none of these". Then:

```bash
python3 scripts/hoops.py profile WORK/me.profile.json --who N --work WORK --features "black knee sleeve, white shoes"
```

Check the printed `median_hsv` is the shirt's hue (green ≈ 40-90), not the wall's. If they pick "none", rerun `who` with another colour or `--n 16`. Use `hoops-player-id` for the details.

## 3. Search everything

```bash
python3 scripts/hoops.py search game1.MOV game2.MOV --profile WORK/me.profile.json --work WORK          # their plays
python3 scripts/hoops.py search game1.MOV game2.MOV --color orange --mode any --work WORK              # anyone's shots
```

The first run scans each file once (about 1 min per 15 min of 4K) and caches the result. Re-running is instant, so search again freely after changing the profile. Kinds:

| kind | means |
|---|---|
| `my-shot` | ball held above their jersey, then a ball flight starting near them within 2 s |
| `my-ball` | ball held above their jersey, no flight seen (a pass, a gather, or the flight was missed) |
| `close-up` | they're big in frame for a while: good footage even without a shot |
| `shot` | (`--mode any`) a ball flight above head height |

The ranking is a starting guess, not an answer. A shot scores high when the hold is short (gather to release in under 1 s) and a ball flight starts near the player as the hold ends. Long holds (dribbling, walking with the ball) score low.

**Blind test on 3 games (55 min of footage, no timestamps):** 216 candidates. After 4 batches of 8 (32 screened), 4 of the person's 5 known shots had been found. The fifth only showed up as an aftermath frame.

## 4. Pre-screen before you show anything

```bash
python3 scripts/hoops.py review --work WORK --batch 8
```

Each candidate gets a 6 s 540p `clip` and a `strip`: 10 frames over 4 s, from the start of the hold, cropped on the player. `review` also stacks the whole batch's strips into one image, `batch-N.strips.jpg`. **Read that image yourself before the person sees anything:**

- **Wrong player** (a teammate in the same colour, green shoes or shorts, a bag): `mark N not-me`. If the profile matches something that isn't a shirt, mention it and tighten the profile.
- **No basketball action** (standing, walking, warm-up, dead ball, the phone moving): `mark N no --note "why"`. Frames where the lens is covered (the phone in a bag) are rejected automatically.
- **Them with the ball, a shot, a drive, a block:** keep it.

Once something is marked, candidates within 4 s of it are hidden, and so are candidates within 10 s of a `not-me` in the same part of the frame (the same wrong player). When a whole stretch is junk (warm-ups before the game, a water break, a different game), `skip IMG_8969 0 2:00` hides it from every later batch. Keep pulling batches until you have 3-6 keepers or the candidates run out.

## 5. Ask: "Is this what you want?"

Send the keepers: one line each, plus the clip (embed the absolute path) or a still from the strip. Then ask one question that has a quick answer:

> Found 4 moments that look like you shooting:
> 1. Game 1, about 9 minutes in: pull-up from the left wing *(clip)*
> 2. ...
>
> Which of these do you want? Any that aren't you? And should I look for more like #2 (drives), or only shots that go in?

Describe moments in words ("early in the second video"), not just raw seconds. Exact times are for your own notes.

## 6. Learn from the answer, then go again

| They say | You do |
|---|---|
| "yes 1 and 3" | `mark` yes, then verify (step 7) |
| "2 isn't me" | `mark 2 not-me`. Compare that crop with their reference crop. If it's a teammate in the same colour, add a distinguishing feature to the profile and screen harder for it. |
| "only makes" | screen for the ball dropping through. Mark misses `no --note miss`. |
| "more like #2" | `review --kinds my-ball,close-up` (drives and finishes often have no clean flight) |
| "the first few minutes are warm-ups" | `skip FILE 0 5:00` |
| "you missed one where I…" | ask which video and roughly how far in ("near the end?"), not a timestamp. Then `skip` everything else, or `hoops-find-timestamp` if they do give a time. |
| "that's enough" | stop and verify |

Repeat steps 4-6. Each `review` shows only unseen, unmarked candidates, at least 30 s apart. Use `--again` to revisit candidates you've already shown.

## 7. Verify and deliver

For every "yes", run `hoops-verify-play` (release, rim, outcome, in/out window) **before telling the person it's a shot**. Strips can mislead. In the blind test, a "rise-up over two defenders" turned out in the 6 fps release sheet to be a pass out of a trap. Then `cut` the final clips and hand back the list: what happens, make or miss, where the file is. Offer the next step, such as stitching the clips into a video (HyperFrames).

## Rules

- **Never show the person a candidate you haven't looked at.** Raw candidates are mostly wrong.
- **Ask small questions often.** Never make the person scrub footage or find times.
- **Never call a shot a make** unless you saw it go in or they said it did.
- **Keep everything in `WORK`** (`marks.json` holds every verdict and note), so the next turn or session picks up where this one stopped.
