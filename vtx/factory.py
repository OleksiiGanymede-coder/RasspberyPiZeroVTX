"""Створює VtxController за секцією [vtx] з config.toml.

Тут зведені параметри лінії для кожного протоколу, щоб решта програми
знала лише назву протоколу.
"""
import logging

from .controller import VtxController
from .links import PigpioLink, SerialLink
from .smartaudio import SmartAudio
from .tramp import Tramp

log = logging.getLogger("vtx")

# протокол -> (швидкість, стоп-біти, лінія в спокої підтягнута до землі)
LINE_PARAMS = {
    "smartaudio": (4800, 2, True),
    "tramp": (9600, 1, False),
}


def create_vtx(vcfg, on_status, on_event):
    """Повертає запущений VtxController. Кидає виняток, якщо pigpiod або порт недоступні."""
    proto = vcfg.get("protocol", "smartaudio").lower()
    if proto not in LINE_PARAMS:
        raise ValueError(f"невідомий протокол {proto}")
    baud, stopbits, pull_down = LINE_PARAMS[proto]
    baud = int(vcfg.get("baud", baud))  # клони SmartAudio іноді хочуть 4600-4900
    link_type = vcfg.get("link", "pigpio")
    if link_type == "pigpio":
        link = PigpioLink(int(vcfg.get("gpio", 4)), baud, stopbits, pull_down)
    else:
        link = SerialLink(vcfg.get("serial_port", "/dev/ttyUSB0"), baud, stopbits)
    if proto == "smartaudio":
        driver = SmartAudio(link, vcfg.get("sa_power_levels_mw", [25, 200, 500, 800]))
    else:
        driver = Tramp(link)
    log.info("%s, %d бод, через %s", proto, baud, link_type)
    ctl = VtxController(driver, on_status, on_event)
    ctl.submit("get")
    return ctl
