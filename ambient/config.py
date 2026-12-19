"""Settings, loaded from an optional JSON file. Every field has a sensible default."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


@dataclass
class Config:
    # Which monitor plays the movie: an index from `--list`, or None for the primary monitor.
    main_monitor: int | None = None
    # Monitor indices (from `--list`) that should NOT get ambient light.
    disabled_monitors: list[int] = field(default_factory=list)

    # "auto" tries dxcam (fast, Windows) and falls back to mss (slower, any OS).
    capture_backend: str = "auto"
    # dxcam output index of the main monitor. `--list` prints dxcam's outputs.
    capture_output: int = 0

    target_fps: float = 30.0 # how many frames per second to capture from the main monitor. Lower = cheaper, but choppier.
    #capture_fps: float = 60.0 (not implemented yet) # how many frames are displayed, if capture > target, then a single frame can be used multiple times at lower cost.
    # Width the main screen is shrunk to before any processing. Smaller = cheaper and blurrier.
    work_width: int = 160

    # "extend": side monitors continue the main screen's edge colour outward (like Ambilight).
    # "mirror": side monitors show the edge strip flipped. More detail, but motion runs backwards.
    sampling: str = "stretch"
    # Thickness of the main screen's edge band that is sampled (0..1 of its width/height).
    strip_depth: float = 0.2
    # Gaussian blur sigma, in work-resolution pixels.
    blur: float = 5.0
    # Overall output brightness (0..1). Dimmer side screens usually feel more immersive.
    brightness: float = 0.8
    # 1.0 = unchanged, 0 = grey, >1 = more vivid.
    saturation: float = 1.4
    # How quickly light fades with distance from the main monitor. 0 = no fade.
    falloff: float = 1.5
    # Crop letterbox / pillarbox bars so top/bottom monitors don't just show black.
    remove_black_bars: bool = True
    # Temporal smoothing, 0..1: share of the previous frame kept each update (see smoothing.py).
    smoothing: float = 0.9
    # Threshold for for how fast the smoothing adapts to scene cuts. Higher = more smoothing, but slower to adapt.
    cut_threshold: float = 150.0 

    def validate(self) -> None:
        checks = [
            (self.capture_backend in ("auto", "dxcam", "mss"), "capture_backend must be auto, dxcam or mss"),
            (self.target_fps > 0, "target_fps must be > 0"),
            (16 <= self.work_width <= 1920, "work_width must be between 16 and 1920"),
            (self.sampling in ("extend", "mirror", "stretch"), "sampling must be extend, mirror or stretch"),
            (0.0 < self.strip_depth <= 1.0, "strip_depth must be in (0, 1]"),
            (self.blur >= 0, "blur must be >= 0"),
            (0.0 <= self.brightness <= 1.0, "brightness must be in [0, 1]"),
            (self.saturation >= 0, "saturation must be >= 0"),
            (self.falloff >= 0, "falloff must be >= 0"),
            (0.0 <= self.smoothing < 1.0, "smoothing must be in [0, 1)"),
            (0.0 < self.cut_threshold <= 255.0, "cut_threshold must be in (0, 255)"),
        ]
        problems = [msg for ok, msg in checks if not ok]
        if problems:
            raise ValueError("Invalid config: " + "; ".join(problems))


def load_config(path: str | Path | None) -> Config:
    """Load settings from JSON. Missing keys keep their defaults; unknown keys are an error (catches typos)."""
    cfg = Config()
    if path is None:
        return cfg
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    known = {f.name for f in fields(Config)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"Unknown config keys: {', '.join(unknown)}. Valid keys: {', '.join(sorted(known))}")
    for key, value in data.items():
        setattr(cfg, key, value)
    cfg.validate()
    return cfg


def dump_defaults() -> str:
    return json.dumps(asdict(Config()), indent=2)
