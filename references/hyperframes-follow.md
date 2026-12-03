# Camera follow + "ME" tag in HyperFrames

These are the pieces that consume `hoops.py camkeys` output in a 1080x1920 HyperFrames composition. Each game clip sits inside a wrapper, and the wrapper is what gets zoomed and panned. The `<video>` itself stays untouched, because GSAP must not animate a `.clip` element.

## Markup

```html
<div id="wrap-shot1" class="wrap" style="z-index:12; transform-origin:0 0;">
  <video id="v-shot1" class="clip" src="assets/clips/shot1.mp4"
         data-start="35.200" data-duration="3.200" data-media-start="1.80"
         data-track-index="0" data-has-audio="true" data-volume="0.8" playsinline></video>
</div>

<!-- one tag layer for the whole film; its clip window decides when it shows -->
<div id="me-tag" class="clip" data-start="33.2" data-duration="2.0" data-track-index="3">
  <div id="me-tag-in"><div id="me-tag-arrow"></div><div id="me-tag-label">ME</div></div>
</div>
```

A slow-motion replay reuses the same file, with `data-playback-rate="0.6"`, `muted` and its own `data-media-start`. Pass the same rate to `camkeys --playback-rate`.

## CSS

The label and arrow hang above the tag point. The arrow tip lands 36 px above it, which is why `camkeys --tag-gap 26` leaves about 10 px of air over the head.

```css
.wrap { position:absolute; inset:0; overflow:hidden; }
.wrap video { width:100%; height:100%; object-fit:cover; }
#me-tag { position:absolute; inset:0; z-index:40; pointer-events:none; }
#me-tag-in { position:absolute; left:0; top:0; width:0; height:0; }
#me-tag-label { position:absolute; left:-62px; top:-118px; width:124px; padding:10px 0;
  text-align:center; border-radius:14px; background:var(--accent,#4ade80); color:#0b0b0b;
  font-family:"Archivo Black"; font-size:40px; line-height:1; box-shadow:0 8px 24px rgba(0,0,0,.35); }
#me-tag-arrow { position:absolute; left:-18px; top:-58px; width:0; height:0;
  border-left:18px solid transparent; border-right:18px solid transparent;
  border-top:22px solid var(--accent,#4ade80); }
```

## Timeline script

```js
const W = 1080, H = 1920;
// pan so (x,y) sits at frame centre at zoom z, clamped so no edge of the video shows
function place(z, x, y) {
  return { tx: Math.min(0, Math.max(W - W * z, W / 2 - x * z)),
           ty: Math.min(0, Math.max(H - H * z, H / 2 - y * z)) };
}
// keys: [[T, camX, camY, tagX, tagY], ...] from `hoops.py camkeys`
function camera(name, z, keys, withTag) {
  const wrap = "#wrap-" + name;
  keys.forEach((k, i) => {
    const [t, cx, cy, hx, hy] = k;
    const p = place(z, cx, cy);
    const v = { scale: z, x: p.tx, y: p.ty };
    const tag = { x: hx * z + p.tx, y: hy * z + p.ty };   // source px -> screen px
    if (i === 0) { tl.set(wrap, v, t); if (withTag) tl.set("#me-tag-in", tag, t); }
    else {
      const d = +(t - keys[i - 1][0]).toFixed(3);
      tl.to(wrap, { ...v, duration: d, ease: "none" }, keys[i - 1][0]);
      if (withTag) tl.to("#me-tag-in", { ...tag, duration: d, ease: "none" }, keys[i - 1][0]);
    }
  });
}
camera("walk",  1.5, WALK_KEYS,  true);   // tag only on the intro clip
camera("shot1", 2.2, SHOT1_KEYS, false);
tl.fromTo("#me-tag-label", { scale: 0 }, { scale: 1, duration: 0.25, ease: "back.out(2.5)" }, 33.2);
```

## Checks

- Snapshot the frame at each shot's release (`npx hyperframes snapshot --at ...`). The player should be in frame, and the ball should stay visible up to the rim. If the ball leaves the top of the frame, lower the zoom.
- The tag should sit just above the head in every snapshot. If it lands on the chest, the shirt mask was split by a logo or the track jumped to another player: re-run `track` with a better seed, or use `keys`.
