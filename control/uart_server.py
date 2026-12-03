"""Прийом команд з UART (або з консолі для перевірки) і відправка відповідей.

Відповіді на команди і асинхронні події VTX пишуться з різних потоків,
тому весь вивід іде через Responder із замком.
"""
import logging
import sys
import threading
import time

log = logging.getLogger("uart")

MAX_LINE_BYTES = 4096  # якщо стільки прийшло без \n, це сміття на лінії, буфер скидається


class Responder:
    """Відправляє рядки відповіді. Поки порт не відкритий, рядки йдуть у журнал."""

    def __init__(self):
        self.lock = threading.Lock()
        self.writer = None  # функція(рядок); підставляє той, хто відкрив порт

    def send(self, line):
        with self.lock:
            if self.writer:
                try:
                    self.writer(line)
                    return
                except Exception as e:  # noqa: BLE001
                    log.warning("не вдалося відправити: %s", e)
            log.info("-> %s", line)


def serial_reader(processor, responder, port, baud, stop):
    """Читає рядки з UART і виконує їх. При помилці порту перевідкриває його кожні 2 с."""
    import serial
    while not stop.is_set():
        try:
            # timeout 0.2 с: read() регулярно повертається, щоб перевірити stop
            with serial.Serial(port, baud, timeout=0.2) as ser:
                log.info("команди: %s, %d бод", port, baud)
                responder.writer = lambda s: ser.write((s + "\r\n").encode("utf-8"))
                buf = b""
                while not stop.is_set():
                    chunk = ser.read(256)
                    if not chunk:
                        continue
                    buf += chunk
                    while b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        reply = processor.handle(raw.decode("utf-8", "replace"))
                        if reply:
                            responder.send(reply)
                    if len(buf) > MAX_LINE_BYTES:
                        buf = b""
        except serial.SerialException as e:
            responder.writer = None
            log.error("UART %s: %s", port, e)
            stop.wait(2)


def stdin_reader(processor, responder, stop):
    """Команди з консолі або файлу (--stdin). Після кінця вводу дає 0,5 с на останній кадр і зупиняє програму."""
    responder.writer = lambda s: print(s, flush=True)
    for line in sys.stdin:
        reply = processor.handle(line)
        if reply:
            responder.send(reply)
    time.sleep(0.5)
    stop.set()
