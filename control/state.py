"""Стан OSD, спільний для потоку команд, потоку VTX і циклу виводу.

Усі зміни йдуть під одним замком. Цикл виводу забирає копію стану
(snapshot_if_needed) і малює вже без замка, щоб не гальмувати прийом команд.
"""
import threading
import time


class OsdState:
    """Елементи OSD, змінні для підстановки і бажані налаштування VTX."""

    def __init__(self):
        self.lock = threading.RLock()
        self.dirty = True
        self.elements = {}  # id -> dict елемента (див. video/osd_render.py)
        # змінні VTX з прочерками, щоб до першої відповіді передавача не було видно {vtx_ch}
        self.vars = {"vtx_freq": "----", "vtx_ch": "--", "vtx_pwr": "", "vtx_pit": ""}
        self.vtx_target = {}  # що задано командами VTX, зберігається командою SAVE

    def mark_dirty(self):
        with self.lock:
            self.dirty = True

    def set_vtx_status(self, st):
        """Колбек VtxController: оновлює змінні {vtx_*} для OSD."""
        with self.lock:
            self.vars.update({
                "vtx_freq": str(st["freq"]),
                "vtx_ch": st["ch"],
                "vtx_pwr": f"{st['power_mw']}mW",
                "vtx_pit": "PIT" if st["pit"] else "",
            })
            self.dirty = True

    def user_vars(self):
        """Змінні, задані командою VAR (без вбудованих), для збереження."""
        with self.lock:
            return {k: v for k, v in self.vars.items() if not k.startswith("vtx_") and k != "time"}

    def snapshot_if_needed(self, now, new_second, refresh_due):
        """Повертає (елементи, змінні) для малювання або None, якщо кадр не змінився.

        new_second: змінилась секунда; має значення лише якщо якийсь текст містить {time}.
        refresh_due: настав час примусового перемальовування.
        """
        with self.lock:
            uses_time = any("{time" in el.get("text", "") for el in self.elements.values())
            if not (self.dirty or (uses_time and new_second) or refresh_due):
                return None
            self.vars["time"] = time.strftime("%H:%M:%S", time.localtime(now))
            self.dirty = False
            return {k: dict(v) for k, v in self.elements.items()}, dict(self.vars)
