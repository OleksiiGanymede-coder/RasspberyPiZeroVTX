"""Емулятори VTX для тестів. Мають той самий метод transact(), що й links.py.

Кожен емулятор повертає відлуння запиту, як на реальній однодротовій лінії,
тому тести перевіряють і відкидання відлуння парсерами.
"""
from vtx.smartaudio import crc8_d5
from vtx.tables import BAND_ORDER, BANDS


class FakeSmartAudio21:
    """VTX SmartAudio 2.1 з рівнями 14/20/23/26 dBm (25/100/200/400 мВт)."""

    def __init__(self):
        self.ch = 32           # R1
        self.freq = 5658
        self.dbm = 14
        self.mode = 0x10       # розблоковано, режим каналу, pit вимкнено
        self.levels = [14, 20, 23, 26]

    def _resp(self, code, payload):
        # LEN включає CRC, як у специфікації
        body = bytes([0xAA, 0x55, code, len(payload) + 1]) + bytes(payload)
        return body + bytes([crc8_d5(body)])

    def transact(self, data, wait, done=None):
        f = data[1:]  # без ведучого 0x00
        assert crc8_d5(f[:-1]) == f[-1], "хост порахував CRC неправильно"
        cmd, p = f[2] >> 1, f[4:4 + f[3]]
        if cmd == 1:
            r = self._resp(0x11, [self.ch, 0, self.mode, self.freq >> 8, self.freq & 255,
                                  self.dbm, len(self.levels) - 1] + self.levels)
        elif cmd == 2:
            self.dbm = p[0] & 0x7F
            r = self._resp(2, [p[0], 0])
        elif cmd == 3:
            self.ch, self.mode = p[0], self.mode & ~1
            self.freq = BANDS[BAND_ORDER[p[0] // 8]][p[0] % 8]
            r = self._resp(3, [p[0], 0])
        elif cmd == 4:
            self.freq, self.mode = p[0] << 8 | p[1], self.mode | 1
            r = self._resp(4, [p[0], p[1], 0])
        else:
            self.mode = (self.mode | 2) if p[0] & 1 else (self.mode & ~2)
            r = self._resp(5, [p[0], 0])
        return b"\x00" + f + b"\xff" + r  # відлуння, байт сміття, відповідь


class FakeTramp:
    """VTX Tramp з діапазоном 5600-5950 МГц і максимумом 600 мВт."""

    def __init__(self):
        self.freq, self.power, self.pit = 5800, 25, 0

    def transact(self, data, wait, done=None):
        c, v = chr(data[1]), data[2] | data[3] << 8
        if c == "F":
            self.freq = v
            return data
        if c == "P":
            self.power = v
            return data
        if c == "I":
            self.pit = 0 if v else 1
            return data
        b = bytearray(16)
        b[0], b[1] = 0x0F, data[1]
        if c == "r":
            b[2:4], b[4:6], b[6:8] = (5600).to_bytes(2, "little"), (5950).to_bytes(2, "little"), \
                (600).to_bytes(2, "little")
        if c == "v":
            b[2:4] = self.freq.to_bytes(2, "little")
            b[4:6] = b[8:10] = self.power.to_bytes(2, "little")
            b[7] = self.pit
        b[14] = sum(b[1:14]) & 0xFF
        return data + bytes(b)
