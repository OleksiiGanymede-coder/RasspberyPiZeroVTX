"""Розбір і виконання текстових команд, що приходять по UART.

Формат: один рядок = одна команда, слова через пробіл, параметри ключ=значення.
Необов'язкова контрольна сума наприкінці у стилі NMEA: *HH, де HH це XOR усіх
байтів UTF-8 до зірочки. Відповідь: рядок "OK ..." або "ERR <команда> <причина>".

Команди змінюють лише OsdState і Osd (фон) та ставлять завдання у VtxController.
До заліза напряму не звертаються.
"""
import logging
import re

from PIL import ImageColor

from vtx.controller import format_status
from vtx.tables import channel_to_freq
from video.osd_render import ANCHORS, ELEMENT_DEFAULTS

from .storage import load_state, save_state

log = logging.getLogger("commands")

CHECKSUM_RE = re.compile(r"\*([0-9A-Fa-f]{2})$")
TYPE_BY_CMD = {"TXT": "text", "RECT": "rect", "IMG": "img"}
VAR_NAME_RE = re.compile(r"[A-Za-z_]\w*")  # ім'я має бути допустимим для {підстановки}

# Межі для VTX FREQ. Ширші за 5,8 ГГц сітку, бо бувають VTX на 4,9 і 6 ГГц;
# точну межу перевіряє сам драйвер (Tramp повідомляє свій діапазон).
FREQ_MIN_MHZ, FREQ_MAX_MHZ = 4900, 6100


def xor_sum(text):
    """Контрольна сума як у NMEA: XOR усіх байтів рядка в UTF-8."""
    c = 0
    for b in text.encode("utf-8"):
        c ^= b
    return c


def parse_kv(s):
    """'x=10 y=20 text=Будь-який текст' -> dict.

    text= завжди останній і забирає решту рядка разом з пробілами.
    Послідовність \\n у тексті стає переводом рядка.
    """
    out = {}
    m = re.search(r"(?:^|\s)text=", s)
    if m:
        out["text"] = s[m.end():].replace("\\n", "\n")
        s = s[:m.start()]
    for tok in s.split():
        if "=" not in tok:
            raise ValueError(f"очікую ключ=значення, отримав '{tok}'")
        k, v = tok.split("=", 1)
        out[k.lower()] = v
    return out


class CommandProcessor:
    """Виконує команди. Метод handle(рядок) повертає рядок відповіді або None."""

    def __init__(self, state, osd, state_file):
        """state: OsdState, osd: Osd (потрібен для фону і перевірки файлів картинок)."""
        self.state = state
        self.osd = osd
        self.state_file = state_file
        self.vtx = None  # VtxController, з'являється після успішного запуску VTX
        self.handlers = {
            "PING": lambda a: "OK PONG",
            "TXT": lambda a: self.cmd_element("TXT", a),
            "RECT": lambda a: self.cmd_element("RECT", a),
            "IMG": lambda a: self.cmd_element("IMG", a),
            "DEL": self.cmd_del,
            "CLR": self.cmd_clr,
            "SHOW": lambda a: self.cmd_show(a, 1),
            "HIDE": lambda a: self.cmd_show(a, 0),
            "BG": self.cmd_bg,
            "VAR": self.cmd_var,
            "LIST": self.cmd_list,
            "GET": self.cmd_get,
            "SAVE": self.cmd_save,
            "LOAD": self.cmd_load,
            "VTX": self.cmd_vtx,
            "STATUS": self.cmd_status,
        }

    def handle(self, line):
        """Розбирає один рядок. Порожні рядки і коментарі (#...) ігноруються."""
        line = line.strip()
        if not line or line.startswith("#"):
            return None
        m = CHECKSUM_RE.search(line)
        if m:
            body = line[:m.start()]
            if xor_sum(body) != int(m.group(1), 16):
                return "ERR CRC"
            line = body
        cmd, _, rest = line.partition(" ")
        cmd = cmd.upper()
        fn = self.handlers.get(cmd)
        if not fn:
            return f"ERR {cmd} невідома команда"
        try:
            return fn(rest.strip())
        except (ValueError, KeyError, IndexError, OSError) as e:
            return f"ERR {cmd} {e}"

    # ------------------------------------------------------------ OSD

    def cmd_element(self, cmd, rest):
        """TXT/RECT/IMG <id> ключ=значення ...

        Усі параметри перевіряються до зміни стану, тож команда з помилкою
        не змінює елемент частково. Повторна команда з тим самим id змінює
        лише передані параметри; якщо тип інший, елемент створюється заново.
        """
        etype = TYPE_BY_CMD[cmd]
        eid, _, params = rest.partition(" ")
        if not eid:
            raise ValueError("потрібен id елемента")
        kv = parse_kv(params)
        defaults = ELEMENT_DEFAULTS[etype]
        for k, v in kv.items():
            if k not in defaults:
                raise ValueError(f"невідомий параметр {k}")
            if isinstance(defaults[k], int):
                try:
                    kv[k] = int(v)
                except ValueError:
                    raise ValueError(f"{k} має бути цілим числом") from None
            if k in ("color", "scolor", "fill") and v:
                ImageColor.getcolor(v, "RGBA")  # кидає ValueError для невідомого кольору
            if k == "align" and v not in ANCHORS:
                raise ValueError("align: left, center або right")
            if k == "file":
                self.osd.image(v)
        st = self.state
        with st.lock:
            el = st.elements.get(eid)
            if el is None or el["type"] != etype:
                el = {"type": etype, **defaults}
            st.elements[eid] = {**el, **kv}
            st.dirty = True
        return f"OK {eid}"

    def cmd_del(self, a):
        with self.state.lock:
            if self.state.elements.pop(a, None) is None:
                raise ValueError(f"немає елемента {a}")
            self.state.dirty = True
        return f"OK {a}"

    def cmd_clr(self, a):
        with self.state.lock:
            self.state.elements.clear()
            self.state.dirty = True
        return "OK"

    def cmd_show(self, a, on):
        with self.state.lock:
            self.state.elements[a]["show"] = on
            self.state.dirty = True
        return f"OK {a}"

    def cmd_bg(self, a):
        if not a:
            raise ValueError("BG #RRGGBB або BG файл.png")
        self.osd.set_background(a)
        self.state.mark_dirty()
        return "OK"

    def cmd_var(self, a):
        """VAR <ім'я> <значення>. Значення може містити пробіли; порожнє теж допустиме."""
        name, _, value = a.partition(" ")
        if not VAR_NAME_RE.fullmatch(name):
            raise ValueError("ім'я змінної: латиниця, цифри, _")
        with self.state.lock:
            self.state.vars[name] = value
            self.state.dirty = True
        return f"OK {name}"

    def cmd_list(self, a):
        with self.state.lock:
            return "OK " + ",".join(self.state.elements)

    def cmd_get(self, a):
        """Параметри елемента у тому самому форматі, в якому їх задають."""
        with self.state.lock:
            el = dict(self.state.elements[a])
        text = el.pop("text", None)
        line = f"OK {a} " + " ".join(f"{k}={v}" for k, v in el.items())
        if text is not None:
            line += " text=" + text.replace("\n", "\\n")
        return line

    # ------------------------------------------------------------ збереження

    def cmd_save(self, a):
        st = self.state
        with st.lock:
            save_state(self.state_file, self.osd.bg_spec, st.elements, st.user_vars(), st.vtx_target)
        return "OK SAVED"

    def cmd_load(self, a):
        self.load()
        return "OK LOADED"

    def load(self):
        """Відновлює фон, елементи, змінні і бажані налаштування VTX зі state.json."""
        data = load_state(self.state_file)
        if not data:
            return
        try:
            self.osd.set_background(data.get("background", "#000000"))
        except ValueError as e:
            # картинку фону могли видалити з теки images; OSD працює далі на старому фоні
            log.warning("фон: %s", e)
        st = self.state
        with st.lock:
            st.elements = data.get("elements", {})
            st.vars.update(data.get("vars", {}))
            st.vtx_target = data.get("vtx", {})
            st.dirty = True

    # ------------------------------------------------------------ VTX

    def cmd_vtx(self, a):
        """VTX GET | FREQ <МГц> | CH <банк><номер> | PWR <мВт> | LVL <n> | PIT ON|OFF.

        Відповідь "OK VTX ..." означає лише, що команду прийнято в чергу.
        Результат обміну з передавачем приходить окремим рядком "VTX ..." або "ERR VTX ...".
        """
        if self.vtx is None:
            raise ValueError("VTX вимкнено або не запустився")
        sub, _, arg = a.partition(" ")
        sub, arg = sub.upper(), arg.strip()
        target = self.state.vtx_target
        if sub == "GET":
            self.vtx.submit("get")
        elif sub in ("FREQ", "CH"):
            freq = int(arg) if sub == "FREQ" else channel_to_freq(arg)
            if not FREQ_MIN_MHZ <= freq <= FREQ_MAX_MHZ:
                raise ValueError(f"частота {FREQ_MIN_MHZ}..{FREQ_MAX_MHZ} МГц")
            self.vtx.submit("freq", freq)
            target["freq"] = freq
        elif sub == "PWR":
            self.vtx.submit("power", int(arg))
            target["power_mw"] = int(arg)
            target.pop("level", None)
        elif sub == "LVL":
            self.vtx.submit("level", int(arg) - 1)  # для людини рівні з 1, у драйвері з 0
            target["level"] = int(arg)
            target.pop("power_mw", None)
        elif sub == "PIT":
            if arg.upper() not in ("ON", "OFF", "1", "0"):
                raise ValueError("VTX PIT ON або OFF")
            on = arg.upper() in ("ON", "1")
            self.vtx.submit("pit", on)
            target["pit"] = on
        else:
            raise ValueError("GET, FREQ, CH, PWR, LVL, PIT")
        return f"OK VTX {sub}"

    def cmd_status(self, a):
        st = self.vtx.status if self.vtx else {}
        vtx = format_status(st) if st else "VTX=none"
        return f"OK ELEMENTS={len(self.state.elements)} BG={self.osd.bg_spec} {vtx}"
