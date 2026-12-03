"""Тести протоколів VTX на емуляторах з tests/fake_vtx.py."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_vtx import FakeSmartAudio21, FakeTramp  # noqa: E402
from vtx.smartaudio import SmartAudio, crc8_d5, sa_frame  # noqa: E402
from vtx.tables import channel_to_freq, freq_to_channel  # noqa: E402
from vtx.tramp import Tramp  # noqa: E402


class TestTables(unittest.TestCase):
    def test_channels(self):
        self.assertEqual(channel_to_freq("r1"), 5658)
        self.assertEqual(freq_to_channel(5800), "F4")
        self.assertIsNone(freq_to_channel(5555))
        with self.assertRaises(ValueError):
            channel_to_freq("X9")


class TestSmartAudio(unittest.TestCase):
    def test_crc(self):
        # еталон з документації TBS: GET_SETTINGS = AA 55 03 00 9F
        self.assertEqual(crc8_d5(bytes([0xAA, 0x55, 0x03, 0x00])), 0x9F)
        self.assertEqual(sa_frame(1).hex(), "aa5503009f")

    def test_sequence(self):
        sa = SmartAudio(FakeSmartAudio21())
        st = sa.refresh()
        self.assertEqual((st["proto"], st["ch"], st["power_mw"]), ("SA2.1", "R1", 25))
        self.assertEqual(st["levels_mw"], [25, 100, 200, 400])
        sa.set_freq(5800)
        self.assertEqual(sa.refresh()["ch"], "F4")
        sa.set_freq(5555)  # нестандартна частота йде через SET_FREQUENCY
        self.assertEqual(sa.refresh()["freq"], 5555)
        sa.set_power_mw(300)  # найближчий рівень 200 або 400, nearest бере перший
        self.assertEqual(sa.refresh()["power_mw"], 200)
        sa.pit(True)
        self.assertTrue(sa.refresh()["pit"])
        sa.pit(False)
        self.assertFalse(sa.refresh()["pit"])
        with self.assertRaises(ValueError):
            sa.set_level(9)


class TestTramp(unittest.TestCase):
    def test_sequence(self):
        tr = Tramp(FakeTramp())
        st = tr.refresh()
        self.assertEqual((st["freq"], st["levels_mw"]), (5800, [25, 100, 200, 400, 600]))
        tr.set_freq(5917)
        tr.set_power_mw(200)
        tr.pit(True)
        st = tr.refresh()
        self.assertEqual((st["ch"], st["power_mw"], st["pit"]), ("R8", 200, True))
        with self.assertRaises(ValueError):
            tr.set_freq(5555)  # поза діапазоном емулятора 5600-5950


if __name__ == "__main__":
    unittest.main()
