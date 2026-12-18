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

**Edge extension (default `sampling: "extend"`).** Each row of a side monitor takes the average colour of a thin band (`strip_depth`, 10%) along the main screen's edge and carries it outward, dimmed by the distance falloff. It shows *light*, not picture content.

This replaced the first design after testing on real hardware. The first version used a **mirrored strip**: the side monitor showed the outer 25% of the main screen flipped, so colours were seamless at the bezel. But flipping the picture also flips motion: something moving right on the main screen moved *left* on the right monitor, which broke immersion. Mirroring is kept as `sampling: "mirror"` for comparison.
*Also rejected:* showing the strip un-flipped. Motion goes the right way, but the screen's inner content sits right against the bezel, creating a visible jump in colour between the screens.

How the averaging works: before sampling, the work image is box-blurred along the axis away from the main monitor (`cv2.blur` with a kernel as wide as the band), so sampling the band's centre gives the band's average.

**Black bars by row median.** A row counts as a bar when its median brightness is low. The median ignores subtitles (text covers far less than half a row). Bars are only cropped when they're symmetric and big enough, so a dark scene with one bright object isn't mistaken for letterboxing.

**Brightness and falloff precomputed into one weight map.** Both are constant, so each frame applies one multiply.

**Convert to 8-bit before upscaling.** The full-resolution resize is the most expensive processing step; doing it on `uint8` rather than `float32` makes it several times cheaper.

**Windows tweaks (`app.py`).** DPI awareness, so 125%/150% display scaling doesn't give wrong monitor positions. `timeBeginPeriod(1)`, because Windows' default sleep resolution (~15.6 ms) makes 30 fps pacing uneven.

## Where the time goes

Measured in a Linux test environment with random 1080p frames (no real capture or display):

- Processing (downscale + bar detection + 2 side monitors): ~3.6 ms
- Plus upscaling to 2 × 1080p: ~6.5 ms total

On your machine, run `python -m ambient --stats` and expect capture and display to dominate. The capture step copies each frame from the GPU to the CPU, and OpenCV's `imshow` copies a full image to each window. Both disappear in the GPU version (phase 3). Write your numbers in the README's performance table.

## Your task: `smoothing.py`

Implement the exponential moving average described in the docstring, then run:

```bash
python -m pytest tests/test_smoothing.py
```

All five tests should pass. Then try `smoothing` values of 0, 0.6 and 0.85 in `config.json` while a movie plays and see how it feels. Optional extra: faster response on scene cuts (described in the docstring). If you do it, add a test for it.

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
