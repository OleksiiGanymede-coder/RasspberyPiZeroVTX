#!/usr/bin/env python3
"""Точка входу: OSD і керування VTX для Raspberry Pi Zero W.

Лише читає налаштування, створює модулі і запускає потоки:
  - прийом команд (control/uart_server.py) у фоновому потоці;
  - обмін з VTX (vtx/controller.py) у своєму потоці;
  - цикл виводу (video/render_loop.py) у головному потоці.
Опис команд і підключення: README.md, будова коду: CLAUDE.md.
"""
import argparse
import logging
import os
import signal
import threading

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib

from control.commands import CommandProcessor
from control.state import OsdState
from control.uart_server import Responder, serial_reader, stdin_reader
from video.framebuffer import FrameBuffer, PngSink
from video.osd_render import Osd
from video.render_loop import run_render
from vtx.factory import create_vtx

log = logging.getLogger("main")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def resolve(base, path):
    """Відносні шляхи з config.toml рахуються від теки, де лежить сам config.toml."""
    return path if os.path.isabs(path) else os.path.join(base, path)


def parse_args():
    ap = argparse.ArgumentParser(description="OSD + VTX для Raspberry Pi Zero")
    ap.add_argument("-c", "--config", default=os.path.join(HERE, "config.toml"))
    ap.add_argument("--sim", metavar="PNG", help="малювати в PNG замість framebuffer")
    ap.add_argument("--size", default="720x576", help="розмір кадру для --sim")
    ap.add_argument("--stdin", action="store_true", help="команди з консолі замість UART")
    ap.add_argument("--no-vtx", action="store_true", help="не запускати керування VTX")
    ap.add_argument("-v", "--verbose", action="store_true", help="докладний журнал, включно з байтами VTX")
    return ap.parse_args()


def main():
    args = parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    with open(args.config, "rb") as f:
        cfg = tomllib.load(f)
    base = os.path.dirname(os.path.abspath(args.config))
    d = cfg.get("display", {})

    if args.sim:
        w, h = (int(v) for v in args.size.lower().split("x"))
        sink = PngSink(args.sim, (w, h))
    else:
        sink = FrameBuffer(d.get("device", "/dev/fb0"))

    state = OsdState()
    osd = Osd(sink.size, d.get("font", DEFAULT_FONT), resolve(base, d.get("images_dir", "images")))
    try:
        osd.set_background(d.get("background", "#000000"))
    except ValueError as e:
        log.warning("фон: %s", e)
    processor = CommandProcessor(state, osd, resolve(base, d.get("state_file", "state.json")))
    processor.load()
    responder = Responder()

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    vcfg = cfg.get("vtx", {})
    if vcfg.get("enabled", False) and not args.no_vtx:
        try:
            processor.vtx = create_vtx(vcfg, state.set_vtx_status, responder.send)
            if vcfg.get("apply_saved", True):
                processor.vtx.apply_target(state.vtx_target)
        except Exception as e:  # noqa: BLE001  OSD має працювати і без VTX
            log.error("VTX не запущено: %s", e)

    if args.stdin:
        reader = threading.Thread(target=stdin_reader, args=(processor, responder, stop), daemon=True)
    else:
        u = cfg.get("uart", {})
        reader = threading.Thread(target=serial_reader, daemon=True,
                                  args=(processor, responder, u.get("port", "/dev/serial0"),
                                        int(u.get("baud", 115200)), stop))
    reader.start()

    run_render(state, osd, sink, float(d.get("fps", 10)), float(d.get("refresh_s", 5)), stop)


if __name__ == "__main__":
    main()
