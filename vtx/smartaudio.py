"""Протокол TBS SmartAudio 1.0, 2.0 і 2.1.

Параметри лінії: 4800 бод, 8 біт, без парності, 2 стоп-біти, half-duplex,
у спокої лінія підтягнута до землі. Фізичний рівень у links.py.

Кадр запиту:  AA 55 CMD LEN [дані] CRC
  CMD = (код_команди << 1) | 1, LEN = кількість байтів даних без CRC.
Кадр відповіді: AA 55 CODE LEN [дані] CRC
  CODE = код команди без зсуву, для GET_SETTINGS він же означає версію протоколу.
  LEN у відповідях за специфікацією включає CRC, але не в усіх клонах; парсер
  пробує обидва варіанти.
CRC8 з поліномом 0xD5 (як DVB-S2), початкове значення 0.
"""
import logging
import time

from .tables import BAND_ORDER, BANDS, dbm_to_mw, freq_to_channel, nearest

log = logging.getLogger("vtx.sa")

# Коди команд SmartAudio
SA_GET_SETTINGS = 0x01
SA_SET_POWER = 0x02
SA_SET_CHANNEL = 0x03
SA_SET_FREQ = 0x04
SA_SET_MODE = 0x05

# Код відповіді на GET_SETTINGS -> версія. 3 означає SmartAudio 2.1.
SA_VERSIONS = {0x01: 1, 0x09: 2, 0x11: 3}

# SmartAudio 1.0 передає потужність не номером рівня, а значенням ЦАП підсилювача.
# Пари мВт -> ЦАП узяті з Betaflight (smartaudio.c), для TBS Unify v1.
SA_V1_DAC = {25: 7, 200: 16, 500: 25, 800: 40}

# Біти байта режиму у відповіді GET_SETTINGS (2.0+)
MODE_FREQ = 0x01      # 1 = VTX у режимі довільної частоти, 0 = у режимі каналу
MODE_PIT = 0x02       # pit mode зараз увімкнено
MODE_UNLOCKED = 0x10  # VTX розблоковано (2.1)

# Біти байта для SET_MODE (інші, ніж у відповіді!)
SET_PIT_IN_RANGE = 0x01  # увімкнути pit mode (in-range)
SET_PIT_CLEAR = 0x04     # вимкнути pit mode
SET_UNLOCK = 0x08        # залишити VTX розблокованим

# Скільки чекати відповідь. VTX відповідає за 50-150 мс, плюс кадр на 4800 бод
# (11 біт на байт, до 15 байтів) займає ще ~35 мс.
REPLY_TIMEOUT_S = 0.35


def crc8_d5(data):
    """CRC8 з поліномом 0xD5, як у SmartAudio. Перевірка: AA 55 03 00 -> 0x9F."""
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0xD5) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def sa_frame(cmd, payload=b""):
    """Складає кадр запиту. cmd: код команди (1..5), payload: дані."""
    body = bytes([0xAA, 0x55, (cmd << 1) | 1, len(payload)]) + bytes(payload)
    return body + bytes([crc8_d5(body)])


def sa_parse(buf, sent, expect):
    """Шукає відповідь у прийнятих байтах.

    buf: усе прийняте (відлуння + можливе сміття + відповідь).
    sent: наш кадр без ведучого 0x00; якщо він є в buf, усе до нього і він сам
          відкидаються як відлуння.
    expect: множина допустимих кодів відповіді. Коди відлуння завжди непарні й
          не збігаються з очікуваними для тієї самої команди, тому навіть
          зіпсоване відлуння не сприймається як відповідь.
    Повертає (код, дані без CRC) або None, якщо повної відповіді ще немає.
    """
    i = buf.find(sent)
    if i >= 0:
        buf = buf[i + len(sent):]
    k = buf.find(b"\xAA\x55")
    while 0 <= k and k + 4 <= len(buf):
        cmd, ln = buf[k + 2], buf[k + 3]
        if cmd in expect:
            for plen in (ln - 1, ln):  # LEN з CRC (за специфікацією) або без (клони)
                end = k + 4 + plen     # індекс байта CRC
                if plen < 0 or end >= len(buf):
                    continue
                # CRC рахують або від AA, або від байта CODE; приймаємо обидва
                if buf[end] in (crc8_d5(buf[k:end]), crc8_d5(buf[k + 2:end])):
                    return cmd, buf[k + 4:end]
        k = buf.find(b"\xAA\x55", k + 1)
    return None


class SmartAudio:
    """Драйвер SmartAudio. Методи блокуючі, викликаються з потоку VtxController."""

    name = "SmartAudio"

    def __init__(self, link, v2_levels_mw=(25, 200, 500, 800)):
        """link: SerialLink або PigpioLink. v2_levels_mw: що означають рівні 0..3 у версії 2.0."""
        self.link = link
        self.v2_levels = list(v2_levels_mw)
        self.version = 0          # 0 = ще не опитували
        self.mode = 0             # останній байт режиму з GET_SETTINGS
        self.levels_mw = list(v2_levels_mw)
        self.dbm_levels = []      # лише для 2.1: таблиця рівнів у dBm від самого VTX

    def _cmd(self, cmd, payload, expect, retries=3):
        """Відправляє команду і чекає відповідь. Кидає TimeoutError після retries спроб."""
        frame = sa_frame(cmd, payload)
        # Ведучий 0x00 дає VTX старт-біт, по якому частина моделей синхронізується
        # після простою лінії. Так само робить Betaflight.
        tx = b"\x00" + frame
        for attempt in range(retries):
            buf = self.link.transact(tx, REPLY_TIMEOUT_S,
                                     lambda b: sa_parse(b, frame, expect) is not None)
            res = sa_parse(buf, frame, expect)
            if res:
                return res
            log.debug("немає відповіді на 0x%02X (спроба %d), rx=%s", cmd, attempt + 1, buf.hex())
            time.sleep(0.1)
        raise TimeoutError(f"VTX не відповів на SmartAudio команду {cmd}")

    def refresh(self):
        """Читає стан VTX. Повертає dict: proto, freq, ch, power_mw, pit, levels_mw."""
        cmd, p = self._cmd(SA_GET_SETTINGS, b"", set(SA_VERSIONS))
        if len(p) < 3:
            raise ValueError(f"коротка відповідь SmartAudio: {p.hex()}")
        self.version = SA_VERSIONS[cmd]
        # Дані: канал, рівень потужності, режим, частота (2 байти, старший першим),
        # для 2.1 ще поточна потужність у dBm, кількість рівнів мінус 1 і самі рівні в dBm.
        ch, pwr, self.mode = p[0], p[1], p[2]
        freq = (p[3] << 8) | p[4] if len(p) >= 5 else 0
        if not (self.mode & MODE_FREQ) or not freq:
            # у режимі каналу поле частоти може бути порожнім, беремо з таблиці
            freq = BANDS[BAND_ORDER[ch // 8]][ch % 8] if ch < 40 else freq
        if self.version == 3 and len(p) >= 8:
            self.dbm_levels = list(p[7:7 + p[6] + 1])
            self.levels_mw = [dbm_to_mw(d) for d in self.dbm_levels]
            power = dbm_to_mw(p[5])
        elif self.version == 1:
            self.levels_mw = list(SA_V1_DAC)
            power = min(SA_V1_DAC, key=lambda mw: abs(SA_V1_DAC[mw] - pwr))
        else:
            self.levels_mw = self.v2_levels
            power = self.v2_levels[pwr] if pwr < len(self.v2_levels) else 0
        return {
            "proto": "SA" + {1: "1.0", 2: "2.0", 3: "2.1"}[self.version],
            "freq": freq,
            "ch": freq_to_channel(freq) or "-",
            "power_mw": power,
            "pit": bool(self.mode & MODE_PIT) if self.version >= 2 else False,
            "levels_mw": self.levels_mw,
        }

    def set_level(self, i):
        """Встановлює рівень потужності за індексом у levels_mw (з нуля)."""
        if not 0 <= i < len(self.levels_mw):
            raise ValueError(f"рівень має бути 1..{len(self.levels_mw)}")
        if self.version == 3:
            # 2.1: передається значення в dBm, старший біт каже VTX, що це саме dBm
            val = self.dbm_levels[i] | 0x80
        elif self.version == 1:
            val = SA_V1_DAC[self.levels_mw[i]]
        else:
            val = i
        self._cmd(SA_SET_POWER, bytes([val]), {SA_SET_POWER})

    def set_power_mw(self, mw):
        """Встановлює найближчий до mw рівень, який підтримує VTX."""
        self.set_level(nearest(self.levels_mw, mw))

    def set_freq(self, freq):
        """Перемикає частоту в МГц.

        Стандартний канал ставиться командою SET_CHANNEL: її розуміють усі версії.
        Якщо VTX уже в режимі довільної частоти або частота нестандартна,
        використовується SET_FREQUENCY (є лише з версії 2.0).
        """
        ch = freq_to_channel(freq)
        if ch and not (self.version >= 2 and self.mode & MODE_FREQ):
            idx = BAND_ORDER.index(ch[0]) * 8 + int(ch[1]) - 1
            self._cmd(SA_SET_CHANNEL, bytes([idx]), {SA_SET_CHANNEL})
        elif self.version >= 2:
            self._cmd(SA_SET_FREQ, bytes([freq >> 8, freq & 0xFF]), {SA_SET_FREQ})
        else:
            raise ValueError("SmartAudio 1.0 вміє лише стандартні канали")

    def pit(self, on):
        """Вмикає або вимикає pit mode.

        Обмеження протоколу: увійти в pit mode без перезапуску можна лише в 2.1.
        У 2.0 ця команда задає, чи стартувати в pit mode після наступного ввімкнення.
        """
        if self.version < 2:
            raise ValueError("pit mode не підтримується SmartAudio 1.0")
        val = SET_PIT_IN_RANGE if on else SET_PIT_CLEAR
        if self.version == 3 and self.mode & MODE_UNLOCKED:
            val |= SET_UNLOCK  # без цього біта 2.1 VTX заблокується на нижчому рівні
        self._cmd(SA_SET_MODE, bytes([val]), {SA_SET_MODE})
