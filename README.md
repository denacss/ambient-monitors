# ambient-monitors

Turns your side monitors into ambient light for whatever is playing on the main one, like Philips Ambilight, but using the screens you already have instead of LED strips.

![Preview: main monitor in the middle, ambient light on left, right and top monitors](docs/preview.jpg)

*Generated with `python -m ambient.preview`. The letterbox bars are detected, so the top monitor gets picture colours instead of black.*

## How it works

```
 main monitor ──► capture ──► downscale ──► crop black bars ──► per side monitor:
   (1920x1080)     (dxcam)    (160x90)                           average the edge band
                                                                 → blur → saturation
                                                                 → brightness × distance falloff
                                                                 → temporal smoothing
                                                                 → upscale → fullscreen window
```

1. **Capture** the main monitor with DXGI Desktop Duplication (`dxcam`). It only delivers a frame when the screen changed, so a paused movie costs almost nothing.
2. **Downscale** to about 160×90 straight away. Ambient light needs colour, not detail, and every later step becomes nearly free on an image this small.
3. **Layout:** monitor positions come from the Windows display arrangement. At startup each side-monitor pixel gets a precomputed lookup (`layout.py`) saying which point of the main screen to sample, so per frame it's a single `cv2.remap`.
4. **Edge extension:** a right-hand monitor takes the average colour of a thin band along the main screen's right edge (row by row) and carries it outward, fading with distance, like Ambilight does with LEDs. Because it shows light rather than picture content, motion can never appear to run the wrong way. A `mirror` mode that shows the edge strip flipped is also available.
5. **Blur, colour and falloff** at low resolution, then a temporal smoothing filter so the light fades instead of flickering.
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

To change settings, copy `config.example.json` to `config.json` and edit it (it's picked up automatically). Try settings on a still frame first:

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
| `sampling` | `"extend"` | `extend`: continue the edge colour outward. `mirror`: show the edge strip flipped (more detail, but motion runs backwards) |
| `strip_depth` | `0.1` | Thickness of the main screen's edge band that is sampled, 0–1 |
| `blur` | `3.0` | Blur strength (sigma in work pixels) |
| `brightness` | `0.6` | Overall brightness, 0–1 |
| `saturation` | `1.1` | Colour intensity; 1 = unchanged |
| `falloff` | `1.5` | How fast the light fades away from the main monitor; 0 = no fade |
| `remove_black_bars` | `true` | Ignore letterbox/pillarbox bars |
| `smoothing` | `0.6` | Share of the previous frame kept each update, 0–1 |

## Performance

Measured with `python -m ambient --stats` while playing a 1080p movie.

| Version | Setup | fps | CPU | Process time |
|---|---|---|---|---|
| Phase 1 (Python, dxcam) | *your machine* | | | |
| Phase 3 (GPU) | | | | |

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
