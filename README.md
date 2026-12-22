# ambient-monitors
![tests](https://github.com/denacss/ambient-monitors/actions/workflows/tests.yml/badge.svg)

![Demo: side monitors glowing with the main screen's colours](docs/ambient-demo.gif)

Turns your side monitors into ambient light for whatever is playing on the main one, like Philips Ambilight, but using the screens you already have instead of LED strips.

## How it works

```
 main monitor ──► capture ──► downscale ──► crop black bars ──► per side monitor:
   (1920x1080)     (dxcam)    (160x90)                           sample the stretched edge strip
                                                                 → blur → saturation
                                                                 → brightness × distance falloff
                                                                 → temporal smoothing
                                                                 → upscale → fullscreen window
```

1. **Capture** the main monitor with DXGI Desktop Duplication (`dxcam`). It only delivers a frame when the screen changed, so a paused movie costs almost nothing.
2. **Downscale** to about 160×90 straight away. Ambient light needs colour, not detail, and every later step becomes nearly free on an image this small.
3. **Layout:** monitor positions come from the Windows display arrangement. At startup each side-monitor pixel gets a precomputed lookup (`layout.py`) saying which point of the main screen to sample, so per frame it's a single `cv2.remap`.
4. **Stretched edge strip:** a right-hand monitor shows the outer 20% of the main screen, un-flipped and stretched across the whole monitor, so motion goes the same direction on both screens. A strong blur turns it into soft light rather than a visible picture. Two alternative modes are available: `extend` (Ambilight-style edge colour, no detail) and `mirror` (the strip flipped, which reverses motion).
5. **Blur, colour and falloff** at low resolution, then adaptive temporal smoothing: calm fades for small changes, fast reactions to scene cuts.
6. **Upscale** with bilinear filtering and show it in a borderless fullscreen window.

![Preview: stretch sampling carries the yellow circle onto the right and top monitors](docs/preview.jpg)
*Simulated with `python -m ambient.preview`: the outer 20% of the main screen is stretched across each side monitor, so the yellow circle near the right edge lights up the right and top monitors.*


## Setup (Windows)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Python 3.10+ is required. `dxcam` is Windows-only; on other systems the app falls back to `mss`, which works but uses more CPU.

## Usage

```bash
python -m ambient --list     # show detected monitors, which side each is on, and capture outputs
python -m ambient --stats    # run, printing fps, per-stage timings and CPU use
python -m ambient            # run quietly
```

Quit from the **tray icon** (right-click → Quit), or press **Esc** or **q** with an ambient window focused.

To change settings, copy `config.example.json` to `config.json` and edit it (it's picked up automatically). 
Changes to `config.json` are applied within a second while the app runs. `main_monitor`, `disabled_monitors`, `capture_backend` and `capture_output` need a restart.
Try settings on a still frame first:

```bash
python -m ambient.preview screenshot.png --layout left,right --out preview.png
```

| Setting | Default | What it does |
|---|---|---|
| `main_monitor` | `null` | Monitor index from `--list`; `null` = primary monitor |
| `disabled_monitors` | `[]` | Monitor indices that should stay untouched |
| `capture_backend` | `"auto"` | `auto`, `dxcam` or `mss` |
| `capture_output` | `0` | dxcam output index of the main monitor (see `--list`) |
| `target_fps` | `30` | Update rate of the ambient light |
| `work_width` | `160` | Processing resolution; lower is cheaper and blurrier |
| `sampling` | `"stretch"` | `stretch`: edge strip stretched outward, motion goes the right way. `extend`: edge colour only, like Ambilight. `mirror`: strip flipped (motion runs backwards) |
| `strip_depth` | `0.2` | How much of the main screen's edge is sampled, 0–1 |
| `blur` | `5.0` | Blur strength (sigma in work pixels) |
| `brightness` | `0.8` | Overall brightness, 0–1 |
| `saturation` | `1.4` | Colour intensity; 1 = unchanged |
| `falloff` | `1.5` | How fast the light fades away from the main monitor; 0 = no fade |
| `remove_black_bars` | `true` | Ignore letterbox/pillarbox bars |
| `smoothing` | `0.9` | Share of the previous frame kept each update, 0–1. Lowered automatically for big changes like scene cuts |
| `cut_threshold` | `150` | Mean pixel difference that counts as a full scene cut. Lower = reacts faster to cuts, but smooths small changes less |

## Performance

Measured with `python -m ambient --stats` (averages over 30+ seconds per run).

**Test setup:** AMD Ryzen 7 9800X3D (8 cores / 16 threads), AMD RX 7900 XT, Windows. Main monitor 2560×1440, side monitors 1080×1920 (portrait, left) and 1920×1080 (right). Default settings, `target_fps` 30.

| Scenario | fps | New frames/s | Capture | Process | Display | Total / frame | CPU |
|---|---|---|---|---|---|---|---|
| Movie (dxcam) | 30.0 | 27.6 | 3.2 ms | 4.9 ms | 8.8 ms | 16.9 ms | 9.2% |
| Game (dxcam) | 30.0 | 29.9 | 3.3 ms | 5.0 ms | 8.5 ms | 16.8 ms | 9.5% |
| Movie paused (dxcam) | 30.0 | 0 | 0.1 ms | 1.2 ms | 1.6 ms | 2.9 ms | 0.8% |
| Movie (mss) | 26.6 | 26.6 | 23.8 ms | 5.8 ms | 8.1 ms | 37.7 ms | 7.9% |

*Paused row measured 22 Dec 2026 with the idle optimisation; the other rows are from the Phase 1 version and will be re-measured.*

CPU is the share of the whole CPU, as in Task Manager. On 16 threads, about 9% is roughly 1.5 threads' worth of work.

**What the numbers show:**

- **Display is the largest cost** (about half of each frame): upscaling the tiny ambient images to full resolution and drawing ~4 million pixels per frame through OpenCV.
- **Process is mostly the downscale** of the full 2560×1440 frame. Everything after it works on ~160×90 images and is cheap.
- **When paused, capture and downscale nearly vanish** thanks to dxcam's change detection. Display used to redraw the same image 30 times a second anyway; that is now skipped (see below).
- **mss capture is ~7× slower** than dxcam (23.8 vs 3.2 ms), so frames no longer fit the 33 ms budget and the app drops below 30 fps. Its CPU use is *lower*, because most of its capture time is spent waiting for Windows rather than computing. mss also has no change detection, so a paused screen still costs a full capture every frame.

### Idle optimisation: skip redraws when nothing visibly changes

When the screen is still, the smoothed ambient image soon stops changing. The display only shows whole colour values (0–255), so if no pixel has moved by at least 0.5 since the last image actually drawn, a redraw would look identical and is skipped. Comparing against the last *drawn* image (not the previous frame) means slow fades still add up and get drawn.

Paused movie, 30 fps, measured before and after in the same session:

| | Display | CPU |
|---|---|---|
| Before | 4.1 ms | ~5.5% |
| After | 1.6 ms | **~0.8%** (~85% less) |

The remaining ~1.6 ms is mostly the window event pump (`cv2.waitKey(1)`), which must run every frame to keep the windows responsive.

**Next steps:**
- Also skip rendering (≈1.2 ms) while paused, not just display.
- Move capture, scaling and display to the GPU (phase 3), aiming for well under 1% CPU.

Processing alone (downscale, crop detection and two side monitors, excluding capture and display) takes about 6.5 ms per frame on a single CPU core in a test environment.

## Known limitations

- **DRM-protected video** (e.g. Netflix in a browser) is often captured as black. Local files and most players are fine.
- **HDR:** with Windows HDR on, captured colours can look washed out.
- **Focus:** clicking an ambient window takes focus from the video player.
- **Capture copies through the CPU.** Removing that is the main goal of the GPU version.

## Roadmap

- [x] **Phase 1:** working Python prototype
- [ ] **Phase 2:** tray icon ✓, engine on a worker thread ✓, idle optimisation ✓, settings window, Qt windows (fix focus stealing), single .exe
- [ ] **Phase 3:** GPU pipeline (Direct3D 11 / wgpu) that never copies frames to the CPU

## Tests

```bash
python -m pytest
```

## What I built

The first commit (the Phase 1 prototype: capture, downscaling, layout mapping and display) was generated with Claude. Everything after that I built myself, with Claude as a tutor and code reviewer:

- **Adaptive temporal smoothing:** blends each frame with the previous one for calm fades, but keeps less of the old frame the bigger the change, so scene cuts are followed almost instantly. How fast it reacts is set by `cut_threshold`.
- **Sampling modes:** switched from mirroring to edge extension after noticing motion ran backwards, then added the stretched edge strip so motion goes the right way and detail near the edge shows up.
- **Live config reload:** the app checks `config.json` once a second and applies new settings while running, without a restart.
- **Engine on a worker thread + tray icon:** moved the main loop into an `Engine` class running on its own thread, so Qt's event loop can own the main thread for the system tray icon.
- **Idle optimisation:** skips redraws once no pixel would visibly change, cutting CPU on a paused video from ~5.5% to ~0.8% (designed and measured by me; final code written with help).
- **Testing and tooling:** unit tests for smoothing, processing and layout, GitHub Actions CI on Windows for every push, and before/after benchmarks with `--stats`.

Built by Denacson Sutharsan. See `docs/` for design notes.
