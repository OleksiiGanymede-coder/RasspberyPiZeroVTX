"""Черга команд VTX і потік, що їх виконує.

Обмін на 4800 бод з повторами займає до секунди, тому команди з UART не чекають
на VTX: вони кладуться в чергу, а результат приходить окремою подією через on_event.
"""
import logging
import queue
import threading
import time

log = logging.getLogger("vtx")


def format_status(st):
    """Стан VTX одним рядком для відповіді по UART."""
    return (f"CH={st['ch']} FREQ={st['freq']} PWR={st['power_mw']} PIT={int(st['pit'])} "
            f"PROTO={st['proto']} LEVELS={','.join(str(x) for x in st['levels_mw'])}")


class VtxController:
    """Виконує команди драйвера (SmartAudio або Tramp) по черзі в окремому потоці.

    on_status(dict) викликається після кожного успішного читання стану,
    on_event(str) отримує рядок "VTX ..." або "ERR VTX ..." для відправки по UART.
    """

    def __init__(self, driver, on_status, on_event):
        self.driver = driver
        self.on_status = on_status
        self.on_event = on_event
        self.status = {}
        self.q = queue.Queue()
        threading.Thread(target=self._run, name="vtx", daemon=True).start()

    def submit(self, op, arg=None):
        """op: get, freq (МГц), power (мВт), level (індекс з нуля), pit (bool)."""
        self.q.put((op, arg))

    def apply_target(self, target):
        """Ставить у чергу збережені налаштування: частоту, потужність, pit mode."""
        if target.get("freq"):
            self.submit("freq", target["freq"])
        if target.get("power_mw"):
            self.submit("power", target["power_mw"])
        elif target.get("level"):
            self.submit("level", target["level"] - 1)
        if "pit" in target:
            self.submit("pit", target["pit"])

    def _run(self):
        while True:
            op, arg = self.q.get()
            try:
                if not self.status and op != "get":
                    # SmartAudio кодує потужність по-різному в різних версіях,
                    # тому до першої зміни треба знати версію
                    self.status = self.driver.refresh()
                if op == "freq":
                    self.driver.set_freq(arg)
                elif op == "power":
                    self.driver.set_power_mw(arg)
                elif op == "level":
                    self.driver.set_level(arg)
                elif op == "pit":
                    self.driver.pit(arg)
                if op != "get":
                    time.sleep(0.15)  # VTX застосовує зміну не миттєво; без паузи читається старий стан
                self.status = self.driver.refresh()
                self.on_status(self.status)
                self.on_event("VTX " + format_status(self.status))
            except Exception as e:  # noqa: BLE001  помилка VTX не повинна зупиняти потік
                log.warning("%s: %s", op, e)
                self.on_event(f"ERR VTX {op.upper()} {e}")
