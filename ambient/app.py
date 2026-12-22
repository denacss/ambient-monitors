"""Entry point: discover monitors, then run capture -> process -> display in a loop."""
from __future__ import annotations

import threading
import argparse
import math
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import Config, dump_defaults, load_config
from .layout import Rect, build_sample_map, classify_side
from .processing import SideRenderer, content_box, downscale, to_display
from .smoothing import smooth


@dataclass
class Monitor:
    index: int
    name: str
    rect: Rect
    primary: bool


def setup_windows_process() -> None:
    """Windows-only tweaks. Harmless no-ops elsewhere."""
    if sys.platform != "win32":
        return
    import ctypes

    try:
        # Without this, display scaling (125%, 150%...) makes Windows report scaled-down
        # monitor sizes and positions, and the windows end up in the wrong place.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor DPI aware
    except Exception:  # noqa: BLE001 - older Windows
        ctypes.windll.user32.SetProcessDPIAware()
    # Default sleep granularity on Windows is ~15.6 ms, too coarse for steady frame pacing.
    ctypes.windll.winmm.timeBeginPeriod(1)


def discover_monitors() -> list[Monitor]:
    from screeninfo import get_monitors

    return [
        Monitor(i, m.name or f"monitor{i}", Rect(m.x, m.y, m.width, m.height), bool(m.is_primary))
        for i, m in enumerate(get_monitors())
    ]


def pick_main(monitors: list[Monitor], cfg: Config) -> Monitor:
    if cfg.main_monitor is not None:
        if not 0 <= cfg.main_monitor < len(monitors):
            raise SystemExit(f"main_monitor={cfg.main_monitor} but only {len(monitors)} monitors were found")
        return monitors[cfg.main_monitor]
    return next((m for m in monitors if m.primary), monitors[0])


def print_monitor_list(monitors: list[Monitor], main: Monitor) -> None:
    from .capture import list_dxcam_outputs

    print("Monitors (OS desktop layout):")
    for m in monitors:
        if m is main:
            role = "MAIN"
        else:
            role = classify_side(main.rect, m.rect) or "overlaps main (ignored)"
        r = m.rect
        print(f"  [{m.index}] {m.name:<16} {r.w}x{r.h} at ({r.x}, {r.y})"
              f"{'  primary' if m.primary else ''}  ->  {role}")
    print("\ndxcam outputs (set capture_output to the MAIN monitor's output):")
    print("  " + list_dxcam_outputs().strip().replace("\n", "\n  "))


class Stats:
    """Prints timings every couple of seconds: the numbers that go in the README."""

    SECTIONS = ("capture", "process", "display")

    def __init__(self, every: float = 2.0):
        self.every = every
        self._reset(time.perf_counter(), time.process_time())

    def _reset(self, wall: float, cpu: float) -> None:
        self.start_wall, self.start_cpu = wall, cpu
        self.frames = 0
        self.new_frames = 0
        self.totals = dict.fromkeys(self.SECTIONS, 0.0)

    def add(self, section: str, seconds: float) -> None:
        self.totals[section] += seconds

    def frame_done(self, got_new_frame: bool) -> None:
        self.frames += 1
        self.new_frames += got_new_frame
        now = time.perf_counter()
        elapsed = now - self.start_wall
        if elapsed < self.every:
            return
        cpu_now = time.process_time()
        # Same convention as Task Manager: share of the *whole* CPU (all cores).
        cpu_pct = 100.0 * (cpu_now - self.start_cpu) / elapsed / (os.cpu_count() or 1)
        ms = {k: 1000.0 * v / max(1, self.frames) for k, v in self.totals.items()}
        print(f"{self.frames / elapsed:5.1f} fps ({self.new_frames / elapsed:4.1f} new) | "
              + " ".join(f"{k} {ms[k]:4.1f}ms" for k in self.SECTIONS)
              + f" | CPU {cpu_pct:4.1f}%", flush=True)
        self._reset(now, cpu_now)

def build_targets(monitors: list[Monitor], main: Monitor, cfg: Config):
    targets = []
    scale = main.rect.w / cfg.work_width  # desktop pixels per work pixel
    for m in monitors:
        if m is main or m.index in cfg.disabled_monitors:
            continue
        side = classify_side(main.rect, m.rect)
        if side is None:
            print(f"[layout] skipping {m.name}: it overlaps the main monitor")
            continue
        out_w = max(4, math.ceil(m.rect.w / scale))
        out_h = max(4, math.ceil(m.rect.h / scale))
        sample_map = build_sample_map(main.rect, m.rect, side, out_w, out_h, cfg.strip_depth, cfg.sampling)
        targets.append((m, side, SideRenderer(sample_map, cfg)))
        print(f"[layout] {m.name}: {side} of main, rendered at {out_w}x{out_h}")

    return targets

class Engine:
    def __init__(self, config_path: Path | None, cfg: Config, show_stats: bool) -> None:
        self.config_path = config_path
        self.cfg = cfg
        self.show_stats = show_stats
        self.running = False

    def run(self) -> None:
        from .capture import create_capture
        from .display import AmbientWindow, close_all, pump_events

        monitors = discover_monitors()
        main = pick_main(monitors, self.cfg)

        targets = build_targets(monitors, main, self.cfg)

        if not targets:
            raise SystemExit("No side monitors to light up. Run with --list to see the detected layout.")

        capture = create_capture(self.cfg.capture_backend, self.cfg.capture_output, main.rect)
        print(f"[capture] using {capture.name} on {main.name}. Press Esc or q in an ambient window, or Ctrl+C, to quit.")
        windows = [AmbientWindow(f"ambient-{m.index}", m.rect) for m, _, _ in targets]

        frame_time = 1.0 / self.cfg.target_fps
        previous: list[np.ndarray | None] = [None] * len(targets)
        shown: list[np.ndarray | None] = [None] * len(targets)   # last image actually drawn, per monitor
        last_cfg_change = self.config_path.stat().st_mtime if self.config_path is not None else None
        last_cfg_check = time.perf_counter()  # seconds since last config check
        check_cfg_time = 1.0  # seconds between checking if the config file changed
        small = None
        checked_size = False
        stats = Stats() if self.show_stats else None
        next_deadline = time.perf_counter()
        self.running = True

        try:
            while self.running:
                t0 = time.perf_counter()
                try:
                    if self.config_path is not None and t0 - last_cfg_check > check_cfg_time:
                        last_cfg_check = t0
                        new_mtime = self.config_path.stat().st_mtime
                        if new_mtime != last_cfg_change:
                            last_cfg_change = new_mtime
                            print(f"[config] reloading {self.config_path}")
                            self.cfg = load_config(self.config_path)

                            targets = build_targets(monitors, main, self.cfg)
                            previous = [None] * len(targets)
                            shown = [None] * len(targets)
                            frame_time = 1.0 / self.cfg.target_fps
                            
                except Exception as e:
                    print(f"[config] error checking config file: {e}")

                frame = capture.grab()
                t1 = time.perf_counter()

                if frame is not None:
                    if not checked_size:
                        checked_size = True
                        if frame.shape[:2] != (main.rect.h, main.rect.w):
                            print(f"[capture] warning: captured {frame.shape[1]}x{frame.shape[0]} but the main "
                                    f"monitor is {main.rect.w}x{main.rect.h}. capture_output may point at the "
                                    "wrong monitor (see --list).")
                    small = downscale(frame, self.cfg.work_width)

                any_changed = False
                if small is not None:
                    h, w = small.shape[:2]
                    box = content_box(small) if self.cfg.remove_black_bars else (0, 0, w - 1, h - 1)
                    rendered = []
                    for i, (_, _, renderer) in enumerate(targets):
                        img = smooth(previous[i], renderer.render(small, box), self.cfg.smoothing, self.cfg.cut_threshold)
                        previous[i] = img
                        rendered.append(img)
                        if shown[i] is None or np.max(np.abs(img - shown[i])) >= 0.5:
                            any_changed = True  
                t2 = time.perf_counter()

                if any_changed:
                    for i, (win, img) in enumerate(zip(windows, rendered)):
                        win.show(to_display(img, win.rect.w, win.rect.h))
                        shown[i] = img                       # remember what is on screen now
                key = pump_events()                          # every frame, no matter what (the mailbox!)

                t3 = time.perf_counter()

                if stats:
                    stats.add("capture", t1 - t0)
                    stats.add("process", t2 - t1)
                    stats.add("display", t3 - t2)
                    stats.frame_done(frame is not None)
                if key in (27, ord("q")):
                    break

                # Frame pacing: sleep until the next deadline; if we fell behind, don't try to catch up.
                next_deadline += frame_time
                sleep_for = next_deadline - time.perf_counter()
                if sleep_for > 0:
                    time.sleep(sleep_for)
                else:
                    next_deadline = time.perf_counter()
        except KeyboardInterrupt:
            pass
        finally:
            capture.close()
            close_all()

                
    def stop(self) -> None:
        self.running = False

def run(config_path: Path | None, cfg: Config, show_stats: bool) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    engine = Engine(config_path, cfg, show_stats)
    worker = threading.Thread(target=engine.run)
    worker.start()

    icon = app.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)  # a built-in icon for now
    tray = QSystemTrayIcon(icon)           
    tray.setToolTip("Ambient Monitor")         

    menu = QMenu()               
    quit_action = menu.addAction("Quit")

    def quit_app():
        engine.stop()
        worker.join()
        app.quit()

    quit_action.triggered.connect(quit_app)


    # Check if the worker thread is still alive every 200 ms. If it has stopped, quit the application.
    def check_worker():
        if not worker.is_alive():
            print("Worker thread has stopped. Exiting application.")
            app.quit()
    # Set up a QTimer to periodically check the worker thread's status
    timer = QTimer()
    timer.timeout.connect(check_worker)
    timer.start(200)

    tray.setContextMenu(menu)
    tray.show()


    print("Ambient Monitor is running in the system tray. Right-click the tray icon to quit.")
    app.exec()
    print("Ambient Monitor has exited.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ambient", description="Ambient light on your side monitors.")
    parser.add_argument("--config", type=Path, help="JSON settings file (default: config.json if it exists)")
    parser.add_argument("--list", action="store_true", help="show detected monitors and capture outputs, then exit")
    parser.add_argument("--stats", action="store_true", help="print fps, per-stage timings and CPU use")
    parser.add_argument("--print-defaults", action="store_true", help="print the default config as JSON and exit")
    args = parser.parse_args(argv)

    if args.print_defaults:
        print(dump_defaults())
        return

    config_path = args.config or (Path("config.json") if Path("config.json").exists() else None)
    cfg = load_config(config_path)
    setup_windows_process()

    if args.list:
        monitors = discover_monitors()
        print_monitor_list(monitors, pick_main(monitors, cfg))
        return
    run(config_path, cfg, show_stats=args.stats)
