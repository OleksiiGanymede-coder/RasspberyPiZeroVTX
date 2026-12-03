"""Збереження стану OSD у JSON на SD-картці (команди SAVE і LOAD, старт програми).

Формат state.json:
  background  колір або ім'я файлу фону
  elements    id -> елемент OSD
  vars        змінні, задані командою VAR
  vtx         бажані налаштування VTX: freq, power_mw або level, pit
"""
import json
import logging
import os

log = logging.getLogger("storage")


def save_state(path, background, elements, user_vars, vtx_target):
    """Пише стан атомарно: спершу у .tmp, потім os.replace.

    Якщо живлення пропаде під час запису, лишиться або старий файл, або новий,
    але не обрізаний. fsync потрібен, бо інакше дані можуть сидіти в кеші ОС.
    """
    data = {"background": background, "elements": elements, "vars": user_vars, "vtx": vtx_target}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_state(path):
    """Повертає dict зі state.json або None, якщо файлу немає чи він зіпсований."""
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        log.warning("стан не прочитано: %s", e)
        return None
