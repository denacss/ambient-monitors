# ambient-monitors
![tests](https://github.com/denacss/ambient-monitors/actions/workflows/tests.yml/badge.svg)

![Demo: side monitors glowing with the main screen's colours](docs/ambient-demo.gif)

Turns your side monitors into ambient light for whatever is playing on the main one, like Philips Ambilight, but using the screens you already have instead of LED strips.

![Preview: main monitor in the middle, ambient light on left, right and top monitors](docs/preview.jpg)

*Generated with `python -m ambient.preview`. The letterbox bars are detected, so the top monitor gets picture colours instead of black.*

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

Press **Esc** or **q** with an ambient window focused, or **Ctrl+C** in the terminal, to stop.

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
- **When paused, capture and downscale nearly vanish** thanks to dxcam's change detection, but display still redraws the same image 30 times a second, so CPU only drops to ~7%.
- **mss capture is ~7× slower** than dxcam (23.8 vs 3.2 ms), so frames no longer fit the 33 ms budget and the app drops below 30 fps. Its CPU use is *lower*, because most of its capture time is spent waiting for Windows rather than computing. mss also has no change detection, so a paused screen still costs a full capture every frame.

**Next steps:**
- Skip rendering and display once the screen is still and smoothing has settled (target: near 0% CPU when paused).
- Move capture, scaling and display to the GPU (phase 3), aiming for well under 1% CPU.

Processing alone (downscale, crop detection and two side monitors, excluding capture and display) takes about 6.5 ms per frame on a single CPU core in a test environment.

## Known limitations

- **DRM-protected video** (e.g. Netflix in a browser) is often captured as black. Local files and most players are fine.
- **HDR:** with Windows HDR on, captured colours can look washed out.
- **Focus:** clicking an ambient window takes focus from the video player.
- **Capture copies through the CPU.** Removing that is the main goal of the GPU version.

## Roadmap

- [x] **Phase 1:** working Python prototype
- [ ] **Phase 2:** layout editor with physical gaps, settings UI, tray icon, auto start/stop when video plays
- [ ] **Phase 3:** GPU pipeline (Direct3D 11 / wgpu) that never copies frames to the CPU

## Tests

```bash
python -m pytest
```

## About this project

Built by Denacson Sutharsan with AI assistance (Claude) for design discussion, code generation and review. Each phase was reviewed, tested on real hardware and committed by me. See `docs/` for design notes.
