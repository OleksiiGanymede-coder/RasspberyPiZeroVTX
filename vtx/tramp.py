"""Протокол IRC Tramp.

Параметри лінії: 9600 бод, 8N1, half-duplex, у спокої лінія вгорі.
Кадр завжди 16 байтів:
  [0]    0x0F, початок кадру
  [1]    команда, ASCII-символ
  [2..13] дані, числа little-endian
  [14]   контрольна сума: сума байтів 1..13 по модулю 256
  [15]   0x00
Команди-запити ('r', 'v') отримують відповідь такого самого формату,
команди встановлення ('F', 'P', 'I') відповіді не мають, тому результат
перевіряється наступним запитом 'v'.
"""
import time

from .tables import freq_to_channel

REPLY_TIMEOUT_S = 0.35   # відповідь приходить за ~100 мс, кадр на 9600 бод ще ~17 мс
SET_PAUSE_S = 0.2        # пауза після команди встановлення; VTX не приймає наступну одразу


def tramp_frame(cmd, value=0):
    """Складає 16-байтовий кадр з командою cmd і 16-бітним значенням value."""
    buf = bytearray(16)
    buf[0] = 0x0F
    buf[1] = ord(cmd)
    buf[2] = value & 0xFF
    buf[3] = (value >> 8) & 0xFF
    buf[14] = sum(buf[1:14]) & 0xFF
    return bytes(buf)


def tramp_parse(buf, sent, cmd):
    """Шукає в buf відповідь на запит cmd, пропустивши відлуння sent. Повертає 16 байтів або None."""
    i = buf.find(sent)
    if i >= 0:
        buf = buf[i + len(sent):]
    k = buf.find(b"\x0F")
    while 0 <= k and k + 16 <= len(buf):
        f = buf[k:k + 16]
        if f[1] == ord(cmd) and (sum(f[1:14]) & 0xFF) == f[14]:
            return f
        k = buf.find(b"\x0F", k + 1)
    return None


def _u16(f, i):
    return f[i] | f[i + 1] << 8


class Tramp:
    """Драйвер Tramp. Методи блокуючі, викликаються з потоку VtxController."""

    name = "Tramp"
    # Tramp приймає потужність у мВт напряму, а VTX повідомляє лише максимум.
    # Рівні для команди LVL беремо з цього списку, обрізаючи по максимуму VTX.
    ALL_LEVELS = [25, 100, 200, 400, 600, 800, 1000]

    def __init__(self, link):
        self.link = link
        self.fmin, self.fmax = 5000, 6000  # уточнюються запитом 'r'
        self.levels_mw = [25, 100, 200, 400, 600]
        self.have_limits = False

    def _query(self, cmd):
        """Запит з відповіддю. Кидає TimeoutError після трьох спроб."""
        tx = tramp_frame(cmd)
        for _ in range(3):
            buf = self.link.transact(tx, REPLY_TIMEOUT_S,
                                     lambda b: tramp_parse(b, tx, cmd) is not None)
            f = tramp_parse(buf, tx, cmd)
            if f:
                return f
            time.sleep(0.1)
        raise TimeoutError(f"VTX не відповів на Tramp запит '{cmd}'")

    def _set(self, cmd, value):
        """Команда без відповіді. 50 мс вистачає, щоб кадр пішов і відлуння повернулось."""
        self.link.transact(tramp_frame(cmd, value), 0.05)
        time.sleep(SET_PAUSE_S)

    def refresh(self):
        """Читає стан VTX. Повертає dict у тому самому форматі, що й SmartAudio.refresh()."""
        if not self.have_limits:
            # 'r': [2..3] мінімальна частота, [4..5] максимальна, [6..7] максимальна потужність
            f = self._query("r")
            self.fmin, self.fmax = _u16(f, 2), _u16(f, 4)
            pmax = _u16(f, 6)
            self.levels_mw = [p for p in self.ALL_LEVELS if p <= pmax] or [pmax]
            self.have_limits = True
        # 'v': [2..3] частота, [4..5] задана потужність, [6] режим керування,
        # [7] pit mode, [8..9] фактична потужність
        f = self._query("v")
        freq = _u16(f, 2)
        actual = _u16(f, 8)
        return {
            "proto": "Tramp",
            "freq": freq,
            "ch": freq_to_channel(freq) or "-",
            "power_mw": actual or _u16(f, 4),  # у pit mode фактична може бути 0
            "pit": bool(f[7]),
            "levels_mw": self.levels_mw,
        }

    def set_freq(self, freq):
        if not self.fmin <= freq <= self.fmax:
            raise ValueError(f"частота поза межами VTX {self.fmin}..{self.fmax}")
        self._set("F", freq)

    def set_power_mw(self, mw):
        self._set("P", int(mw))

    def set_level(self, i):
        """Рівень за індексом у levels_mw (з нуля)."""
        if not 0 <= i < len(self.levels_mw):
            raise ValueError(f"рівень має бути 1..{len(self.levels_mw)}")
        self.set_power_mw(self.levels_mw[i])

    def pit(self, on):
        # 'I' задає стан "активний": 1 = нормальна робота, 0 = pit mode (як у Betaflight)
        self._set("I", 0 if on else 1)
