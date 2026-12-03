"""Вивід готового кадру (PIL.Image) на екран через Linux framebuffer.

З драйвером vc4-kms-v3d ядро емулює /dev/fb0 поверх DRM, і все записане туди
видно на виході, поки жодна інша програма не захопила DRM. Для композитного
виходу Pi Zero це 720x576 (PAL) або 720x480 (NTSC).

PngSink має той самий інтерфейс (size, show) і зберігає кадр у файл. Ним
користуються тести і запуск з --sim на ПК без Raspberry Pi.
"""
import logging
import os
import struct

import numpy as np

log = logging.getLogger("video")

# ioctl FBIOGET_VSCREENINFO з linux/fb.h: повертає struct fb_var_screeninfo.
# Перші шість полів u32: xres, yres, xres_virtual, yres_virtual, xoffset, yoffset.
# Розмір структури 160 байтів.
FBIOGET_VSCREENINFO = 0x4600
FB_VAR_SIZE = 160


def _sysfs(name, key):
    with open(f"/sys/class/graphics/{name}/{key}") as f:
        return f.read().strip()


class FrameBuffer:
    """Пише кадр у /dev/fbN з перетворенням у формат пікселя, який задав драйвер."""

    def __init__(self, device="/dev/fb0"):
        name = os.path.basename(device)
        vw, vh = (int(v) for v in _sysfs(name, "virtual_size").split(","))
        self.bpp = int(_sysfs(name, "bits_per_pixel"))
        try:
            # stride (байтів на рядок) буває більшим за ширину * байти на піксель через вирівнювання
            self.stride = int(_sysfs(name, "stride"))
        except OSError:
            self.stride = vw * self.bpp // 8
        self.size = (vw, vh)
        self.offset = 0
        self.fd = open(device, "r+b", buffering=0)
        try:
            # Віртуальна область може бути вдвічі вищою (подвійна буферизація).
            # Видимий розмір і зсув беремо з ioctl, sysfs їх не дає.
            import fcntl
            var = fcntl.ioctl(self.fd, FBIOGET_VSCREENINFO, bytes(FB_VAR_SIZE))
            xres, yres, _, _, _, yoff = struct.unpack_from("6I", var)
            if xres and yres:
                self.size = (xres, yres)
                self.offset = yoff * self.stride
        except OSError:
            pass
        try:
            # курсор консолі блимає поверх кадру, якщо його не вимкнути
            with open("/sys/class/graphics/fbcon/cursor_blink", "w") as f:
                f.write("0")
        except OSError:
            pass
        log.info("%s: %dx%d, %d bpp, stride %d", device, *self.size, self.bpp, self.stride)

    def show(self, img):
        """Перетворює кадр у формат framebuffer і записує одним блоком."""
        w, h = self.size
        if img.size != self.size:
            img = img.resize(self.size)
        if self.bpp == 16:
            # RGB565: 5 біт червоного, 6 зеленого, 5 синього, little-endian.
            # Зсуви >>3 і >>2 відкидають молодші біти 8-бітних каналів.
            a = np.asarray(img.convert("RGB"), dtype=np.uint16)
            px = ((a[:, :, 0] >> 3) << 11) | ((a[:, :, 1] >> 2) << 5) | (a[:, :, 2] >> 3)
            rows = px.astype("<u2").view(np.uint8).reshape(h, w * 2)
        elif self.bpp == 32:
            # XRGB8888 у пам'яті лежить як B, G, R, X
            rows = np.asarray(img.convert("RGBA"))[:, :, [2, 1, 0, 3]].reshape(h, w * 4)
        elif self.bpp == 24:
            rows = np.asarray(img.convert("RGB"))[:, :, ::-1].reshape(h, w * 3)
        else:
            raise RuntimeError(f"формат {self.bpp} bpp не підтримується")
        if rows.shape[1] < self.stride:
            rows = np.pad(rows, ((0, 0), (0, self.stride - rows.shape[1])))
        self.fd.seek(self.offset)
        self.fd.write(np.ascontiguousarray(rows).tobytes())


class PngSink:
    """Замість екрана зберігає кожен кадр у PNG-файл."""

    def __init__(self, path, size):
        self.path = path
        self.size = size

    def show(self, img):
        img.save(self.path)
