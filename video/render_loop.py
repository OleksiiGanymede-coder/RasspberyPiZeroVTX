"""Цикл виводу: перемальовує кадр, коли змінився стан OSD.

Перемальовування всього кадру 720x576 на Pi Zero займає порядку 100 мс, тому
кадр не малюється безперервно, а лише коли:
  - стан позначено як змінений (команда по UART або нові дані VTX);
  - у тексті є {time} і змінилась секунда;
  - минуло refresh_s секунд (якщо консоль або інша програма затерла framebuffer).
"""
import logging
import time

log = logging.getLogger("video")


def run_render(state, osd, sink, fps, refresh_s, stop):
    """Працює, доки не встановлено stop (threading.Event).

    state: control.state.OsdState, osd: video.osd_render.Osd,
    sink: FrameBuffer або PngSink, fps: як часто перевіряти, чи треба малювати.
    """
    period = 1.0 / fps
    last_sec, last_full = None, 0.0
    while not stop.is_set():
        now = time.time()
        sec = int(now)
        snap = state.snapshot_if_needed(now, sec != last_sec, now - last_full >= refresh_s)
        if snap:
            elements, variables = snap
            try:
                sink.show(osd.render(elements, variables))
            except Exception as e:  # noqa: BLE001  помилка виводу не зупиняє прийом команд
                log.error("вивід кадру: %s", e)
            last_full = now
        last_sec = sec
        stop.wait(period)
