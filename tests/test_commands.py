"""Тести команд UART, малювання кадру і перетворення пікселів для framebuffer."""
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from control.commands import CommandProcessor, xor_sum  # noqa: E402
from control.state import OsdState  # noqa: E402
from video.framebuffer import FrameBuffer  # noqa: E402
from video.osd_render import Osd  # noqa: E402

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


class TestCommands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = OsdState()
        self.osd = Osd((720, 576), FONT, self.tmp.name)
        self.p = CommandProcessor(self.state, self.osd, os.path.join(self.tmp.name, "state.json"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_text_and_vars(self):
        h = self.p.handle
        self.assertEqual(h("TXT alt x=60 y=120 text=Висота: {alt} м"), "OK alt")
        self.assertEqual(h("VAR alt 152"), "OK alt")
        self.assertIn("text=Висота: {alt} м", h("GET alt"))
        img = self.osd.render(self.state.elements, self.state.vars)
        self.assertEqual(img.size, (720, 576))
        self.assertIsNotNone(img.getbbox())  # на чорному фоні щось намальовано

    def test_error_does_not_change_element(self):
        h = self.p.handle
        h("TXT a x=10 text=hi")
        self.assertTrue(h("TXT a x=99 y=foo").startswith("ERR TXT"))
        self.assertEqual(self.state.elements["a"]["x"], 10)

    def test_checksum(self):
        body = "PING"
        self.assertEqual(self.p.handle(f"{body}*{xor_sum(body):02X}"), "OK PONG")
        self.assertEqual(self.p.handle("PING*00"), "ERR CRC")

    def test_save_load(self):
        h = self.p.handle
        h("RECT plate x=40 y=470 w=640 h=70 fill=#00000090 width=0")
        h("VAR alt 5")
        self.assertEqual(h("SAVE"), "OK SAVED")
        h("CLR")
        self.assertEqual(h("LOAD"), "OK LOADED")
        self.assertIn("plate", self.state.elements)
        self.assertEqual(self.state.vars["alt"], "5")

    def test_vtx_without_controller(self):
        self.assertTrue(self.p.handle("VTX CH R1").startswith("ERR VTX"))


class TestFrameBufferFormats(unittest.TestCase):
    def test_formats(self):
        # червоний піксель у кожному форматі: RGB565 = 0xF800, BGRX = 00 00 FF FF, BGR = 00 00 FF
        for bpp, stride, first in ((16, 1440, "00f8"), (32, 2880, "0000ffff"), (24, 2176, "0000ff")):
            fb = FrameBuffer.__new__(FrameBuffer)
            fb.size, fb.bpp, fb.stride, fb.offset, fb.fd = (720, 576), bpp, stride, 0, io.BytesIO()
            fb.show(Image.new("RGB", (720, 576), (255, 0, 0)))
            data = fb.fd.getvalue()
            self.assertEqual(len(data), stride * 576)
            self.assertTrue(data.hex().startswith(first))


if __name__ == "__main__":
    unittest.main()
