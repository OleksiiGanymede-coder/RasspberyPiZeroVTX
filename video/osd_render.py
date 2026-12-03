"""Малювання кадру: фон і елементи OSD поверх нього.

Елемент OSD це dict з ключем type (text, rect, img) і параметрами з ELEMENT_DEFAULTS.
Елементи створює і змінює control/commands.py, зберігає control/state.py,
а тут вони лише малюються. Сам кадр на екран виводить video/framebuffer.py.
"""
import logging
import os

from PIL import Image, ImageColor, ImageDraw, ImageFont

log = logging.getLogger("video")

# Параметри за замовчуванням. Тип значення задає тип параметра:
# int приводиться з тексту команди до числа, str лишається рядком.
ELEMENT_DEFAULTS = {
    "text": {"x": 20, "y": 20, "size": 28, "color": "#FFFFFF", "stroke": 2,
             "scolor": "#000000", "align": "left", "show": 1, "text": ""},
    "rect": {"x": 0, "y": 0, "w": 100, "h": 40, "color": "#FFFFFF", "width": 2,
             "fill": "", "show": 1},
    "img": {"x": 0, "y": 0, "file": "", "show": 1},
}

# align -> anchor Pillow: перша літера по горизонталі (l, m, r), друга 'a' = верх тексту.
# Тобто x,y це лівий, середній або правий верхній кут напису.
ANCHORS = {"left": "la", "center": "ma", "right": "ra"}


class _Vars(dict):
    """Невідома змінна лишається в тексті як є ({alt}), а не ламає малювання."""

    def __missing__(self, key):
        return "{" + key + "}"


def fill_vars(text, variables):
    """Підставляє {змінні} у текст. Якщо фігурні дужки поставлені криво, повертає текст як є."""
    try:
        return text.format_map(_Vars(variables))
    except (ValueError, IndexError, AttributeError, KeyError):
        return text


class Osd:
    """Тримає фон, кеш шрифтів і картинок, малює кадр."""

    def __init__(self, size, font_path, images_dir):
        """size: (ширина, висота) кадру. images_dir: звідки беруться файли для BG і IMG."""
        self.size = size
        self.font_path = font_path
        self.images_dir = images_dir
        self._fonts = {}   # розмір -> шрифт; завантаження TTF на Pi Zero займає десятки мс
        self._images = {}  # ім'я файлу -> RGBA
        self.bg_spec = "#000000"
        self._bg = Image.new("RGB", size, (0, 0, 0))

    def font(self, size):
        if size not in self._fonts:
            try:
                self._fonts[size] = ImageFont.truetype(self.font_path, size)
            except OSError:
                log.warning("шрифт %s не знайдено, беру вбудований (без кирилиці)", self.font_path)
                self._fonts[size] = ImageFont.load_default(size)
        return self._fonts[size]

    def _path(self, name):
        # basename не дає вийти за межі теки images через ../
        path = os.path.join(self.images_dir, os.path.basename(name))
        if not os.path.isfile(path):
            raise ValueError(f"немає файлу {os.path.basename(name)} у {self.images_dir}")
        return path

    def image(self, name):
        """Картинка з теки images у форматі RGBA. Кидає ValueError, якщо файлу немає."""
        if name not in self._images:
            self._images[name] = Image.open(self._path(name)).convert("RGBA")
        return self._images[name]

    def set_background(self, spec):
        """spec: колір (#RRGGBB) або ім'я файлу з images. Картинка розтягується на весь кадр."""
        spec = spec.strip()
        if spec.startswith("#"):
            bg = Image.new("RGB", self.size, ImageColor.getrgb(spec))
        else:
            bg = Image.open(self._path(spec)).convert("RGB").resize(self.size, Image.LANCZOS)
        self._bg = bg  # заміна посилання атомарна, потік малювання не побачить половину фону
        self.bg_spec = spec

    def render(self, elements, variables):
        """Повертає новий кадр. elements: dict id -> елемент, малюються в порядку додавання."""
        frame = self._bg.copy()
        draw = ImageDraw.Draw(frame)
        for eid, el in elements.items():
            if not int(el.get("show", 1)):
                continue
            try:
                self._draw(frame, draw, el, variables)
            except Exception as e:  # noqa: BLE001  один зламаний елемент не валить весь кадр
                log.warning("елемент %s: %s", eid, e)
        return frame

    def _draw(self, frame, draw, el, variables):
        t, x, y = el["type"], int(el["x"]), int(el["y"])
        if t == "text":
            # stroke: обведення в пікселях, без нього білий текст губиться на світлому фоні
            draw.text((x, y), fill_vars(el["text"], variables), font=self.font(int(el["size"])),
                      fill=el["color"], stroke_width=int(el["stroke"]), stroke_fill=el["scolor"],
                      anchor=ANCHORS.get(el["align"], "la"))
        elif t == "rect":
            w, h = int(el["w"]), int(el["h"])
            if el["fill"]:
                # ImageDraw не змішує прозорість, тому заливка малюється окремим шаром
                # і накладається з маскою: так працює #RRGGBBAA
                layer = Image.new("RGBA", (w, h), ImageColor.getcolor(el["fill"], "RGBA"))
                frame.paste(layer, (x, y), layer)
            if int(el["width"]) > 0 and el["color"]:
                draw.rectangle([x, y, x + w - 1, y + h - 1], outline=el["color"], width=int(el["width"]))
        elif t == "img" and el["file"]:
            img = self.image(el["file"])
            frame.paste(img, (x, y), img)  # альфа-канал картинки працює як маска
