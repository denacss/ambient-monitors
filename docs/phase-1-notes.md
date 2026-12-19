# Phase 1 design notes

Read this alongside the code. Each section says what a file does, why it works that way, and what was rejected.

## File map

| File | Role | Runs |
|---|---|---|
| `layout.py` | Which side each monitor is on; per-pixel sampling maps | Once at startup |
| `processing.py` | Downscale, black-bar detection, render one side monitor, upscale | Every frame |
| `smoothing.py` | Temporal smoothing (**your task**) | Every frame |
| `capture.py` | dxcam / mss screen capture | Every frame |
| `display.py` | Fullscreen OpenCV windows | Every frame |
| `app.py` | CLI, monitor discovery, main loop, stats | — |
| `preview.py` | Render a still image onto simulated monitors | Tool |
| `config.py` | Settings with defaults and validation | Startup |

## Key decisions

**Downscale first, to ~160×90.** Ambient light only needs rough colour. Shrinking immediately makes every later step operate on ~14,000 pixels instead of ~2 million, which is why plain Python + NumPy is fast enough. `INTER_AREA` averages all pixels under each output pixel, which also removes fine-detail flicker.
*Rejected:* processing at full resolution and blurring with a huge kernel. Same result, 100× the work.

**Precomputed sampling maps (`layout.py`).** Monitor geometry doesn't change while running, so each side-monitor pixel's source coordinate is computed once. Each frame is then a single `cv2.remap`. The maps are stored *normalised* (0–1 across the picture area), so cropping black bars only needs a multiply-add per frame instead of rebuilding the maps.
*Rejected:* slicing the edge strip and resizing it per frame. Simple for left/right, but it can't handle monitors offset vertically, portrait monitors or diagonal placement.

**Sampling: stretch (default `sampling: "stretch"`).** Each side monitor shows the outer `strip_depth` (20%) of the main screen, un-flipped and stretched across the whole monitor. The far edge of the side monitor shows the very edge of the main screen, so motion goes the same direction on both screens. A strong blur (`blur: 5`) turns the stretched strip into soft light rather than a visible picture.

I tried three approaches on my own setup before settling on this:

1. **Mirror** (first version): the edge strip shown *flipped*, so colours were seamless at the bezel. But flipping the picture also flips motion: something moving right on the main screen moved *left* on the right monitor. In games, where the camera turns the whole picture, this was nauseating, since your peripheral vision says you're turning the other way. Kept as `sampling: "mirror"` for comparison.
2. **Extend**: each row takes the *average* colour of a thin band along the edge and carries it outward, like Ambilight. No motion problems at all, but no detail either; it felt flat. Kept as `sampling: "extend"`.
3. **Stretch**: motion goes the right way and there's more detail than extend. The downsides are a colour jump at the bezel (the side monitor starts with content from 20% inside the main screen) and exaggerated speed, since 20% of the screen is spread over a whole monitor. With enough blur neither bothered me, in movies or games.

How extend's averaging works: before sampling, the work image is box-blurred across the edge band (`cv2.blur` with a kernel as wide as the band), so sampling the band's centre gives its average colour.

**Black bars by row median.** A row counts as a bar when its median brightness is low. The median ignores subtitles (text covers far less than half a row). Bars are only cropped when they're symmetric and big enough, so a dark scene with one bright object isn't mistaken for letterboxing.

**Brightness and falloff precomputed into one weight map.** Both are constant, so each frame applies one multiply.

**Convert to 8-bit before upscaling.** The full-resolution resize is the most expensive processing step; doing it on `uint8` rather than `float32` makes it several times cheaper.

**Windows tweaks (`app.py`).** DPI awareness, so 125%/150% display scaling doesn't give wrong monitor positions. `timeBeginPeriod(1)`, because Windows' default sleep resolution (~15.6 ms) makes 30 fps pacing uneven.

## Where the time goes

Measured in a Linux test environment with random 1080p frames (no real capture or display):

- Processing (downscale + bar detection + 2 side monitors): ~3.6 ms
- Plus upscaling to 2 × 1080p: ~6.5 ms total

On your machine, run `python -m ambient --stats` and expect capture and display to dominate. The capture step copies each frame from the GPU to the CPU, and OpenCV's `imshow` copies a full image to each window. Both disappear in the GPU version (phase 3). Write your numbers in the README's performance table.

## Temporal smoothing (`smoothing.py`)

**Problem:** without smoothing, every flash and flicker on the main screen hits the side monitors instantly, which is distracting in peripheral vision.

**Basic solution:** an exponential moving average. Each update keeps a share $a$ of the previous output and takes the rest from the new frame:

$$\text{out} = a \cdot \text{previous} + (1 - a) \cdot \text{current}$$

With `smoothing = 0.9` the light is very calm, but it reacts slowly: a scene cut took a long time to fully change colour.

**Adaptive smoothing:** I wanted the calm look for small changes but fast reactions to cuts. Each update, I measure how different the new frame is from the previous output (mean absolute difference $d$, in pixel values), and lower the smoothing for big changes:

$$s = \min\left(\frac{d}{c},\ 1\right), \qquad a_{\text{eff}} = a \cdot (1 - s)$$

where $c$ is `cut_threshold`.

Small changes keep almost the full $a$; a change of cut_threshold or more is applied instantly. The `min` caps $s$ at 1 so $a_{\text{eff}}$ never goes negative, which would make the light overshoot past the new colour.

**Choosing the cut threshold (`cut_threshold`, default 150):** I started by dividing by 255 (the largest possible difference), then tried lower values by testing in movies and games. It's now a setting in `config.json`, so it can be tuned while the app runs thanks to live reloading; 150 is the default I settled on. Note that the frames reaching `smooth` are already dimmed by `brightness` and the distance falloff, so real cuts give much smaller differences than 255. Lower values react faster to cuts but also smooth small changes slightly less.

**Finding:** a menu I tested still changed slowly. It turned out to have a fade animation, which spreads the change over many frames, so each frame-to-frame difference is small. That's correct behaviour: fades should be followed smoothly, not treated as cuts.

**Tests:** small changes should behave almost like plain blending (`test_blends_by_amount`, tolerance 0.05), and a complete change should be applied instantly (`test_big_change_reacts_faster`).

**Known limitations / future work:**
- Smoothing is per update, not per second, so changing `target_fps` changes how it feels. A time-based version ("settle in 150 ms") would fix that.
- Steady movement like the mouse or a camera pan is a series of small changes, so it gets full smoothing and visible lag. Adapting to the *speed* of change, like the 1€ filter, could help.



## Testing checklist on your PC

1. `python -m ambient --list`: are the sides right? Does the dxcam output for your main monitor match `capture_output`?
2. `python -m ambient --stats` with a movie fullscreen. Note fps and CPU%.
3. Try a letterboxed film with subtitles. Do top/bottom monitors stay coloured?
4. Pause the movie. Does CPU drop?
5. Try with `"capture_backend": "mss"` and compare CPU. That difference is a good README number.

## Questions you should be able to answer (interview prep)

- Why downscale before doing anything else?
- Why does the default mode extend the edge colour instead of mirroring the edge strip? (Hint: motion direction.)
- Why does the bar detection use the median instead of the mean or max?
- What does `smoothing = 0.6` mean in terms of how fast the light reacts to a cut?
- Where does the remaining CPU time go, and how would a GPU version remove it?
- What happens if the user unplugs a side monitor while it's running? (Currently: nothing graceful. Good phase 2 item.)
