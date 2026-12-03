"""Частотна сітка 5,8 ГГц і перерахунок потужностей.

Використовується драйверами протоколів (smartaudio.py, tramp.py) і розбором
команд (control/commands.py) для перекладу назви каналу в частоту.
"""

# Стандартні канали аналогового FPV, частоти в МГц.
# Порядок каналів усередині банку саме такий, як у прошивках VTX (A1 = 5865, а не 5725).
BANDS = {
    "A": [5865, 5845, 5825, 5805, 5785, 5765, 5745, 5725],  # Boscam A
    "B": [5733, 5752, 5771, 5790, 5809, 5828, 5847, 5866],  # Boscam B
    "E": [5705, 5685, 5665, 5645, 5885, 5905, 5925, 5945],  # Boscam E
    "F": [5740, 5760, 5780, 5800, 5820, 5840, 5860, 5880],  # Fatshark / ImmersionRC
    "R": [5658, 5695, 5732, 5769, 5806, 5843, 5880, 5917],  # Raceband
}

# У SmartAudio канал передається одним байтом: номер_банку * 8 + (номер_каналу - 1),
# де банки йдуть саме в такому порядку. Наприклад R1 = 4 * 8 + 0 = 32.
BAND_ORDER = "ABEFR"

# SmartAudio 2.1 повідомляє рівні в dBm. Округлення 10^(dBm/10) дає некрасиві числа
# (26 dBm = 398 мВт), тому для типових значень беремо ті, що пишуть у документації VTX.
DBM_TO_MW = {14: 25, 20: 100, 23: 200, 26: 400, 27: 500, 28: 600, 29: 800, 30: 1000}


def channel_to_freq(name):
    """'R1' -> 5658. Кидає ValueError для невідомого банку або номера поза 1..8."""
    name = name.strip().upper()
    if len(name) != 2 or name[0] not in BANDS or name[1] not in "12345678":
        raise ValueError(f"невідомий канал {name}, приклад: R1, F4, A8")
    return BANDS[name[0]][int(name[1]) - 1]


def freq_to_channel(freq):
    """5658 -> 'R1'. Для нестандартної частоти повертає None.

    Деякі частоти є в двох банках (5880 = F8 = R7), тоді повертається перший
    за порядком BAND_ORDER.
    """
    for band in BAND_ORDER:
        if freq in BANDS[band]:
            return band + str(BANDS[band].index(freq) + 1)
    return None


def nearest(values, target):
    """Індекс елемента values, найближчого до target. Так PWR 300 обирає рівень 200 або 400."""
    return min(range(len(values)), key=lambda i: abs(values[i] - target))


def dbm_to_mw(dbm):
    """Потужність у dBm -> мВт. P[мВт] = 10^(P[dBm] / 10), бо 0 dBm це 1 мВт."""
    return DBM_TO_MW.get(dbm, int(round(10 ** (dbm / 10))))
