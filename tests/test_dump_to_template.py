import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dump_to_obk_template as tpl  # noqa: E402


def synthetic_dump() -> bytes:
    d = bytearray(0x2000)
    # .data triple at 0x100: RAM base, RAM end, flash src (file off 0x1000)
    struct.pack_into("<III", d, 0x100, tpl.RAM_BASE, tpl.RAM_BASE + 0x1000, tpl.XIP_BASE + 0x1000)
    # switch cfg at RAM+0x10 (file 0x1010): relay=19 high, led=6 low, button=7
    d[0x1010:0x1015] = bytes([19, 1, 6, 0, 7])
    # switch pattern at 0x200, literal slot at 0x300 -> imm8 = (0x300-0x204)/4
    imm8 = (0x300 - 0x204) // 4
    d[0x200:0x208] = bytes([imm8, 0x4C, 0x03, 0x22, 0x01, 0x21, 0x20, 0x78])
    struct.pack_into("<I", d, 0x300, tpl.RAM_BASE + 0x10)
    # meter pattern at 0x400: kind=1 (BL0937), cf=20, cf1=21, sel=22
    pattern = bytes([
        1, 0x23, 0x8D, 0xF8, 0x34, 0x30,
        20, 0x23, 0x8D, 0xF8, 0x38, 0x30,
        21, 0x23, 0x8D, 0xF8, 0x39, 0x30,
        22, 0x23, 0x8D, 0xF8, 0x3A, 0x30,
    ])
    d[0x400:0x400 + len(pattern)] = pattern
    # dh_pid KV node at 0x600
    name = b"dh_pid"
    value = b"2MWESf"
    d[0x600:0x604] = b"KV40"
    struct.pack_into("<I", d, 0x600 + 4, 20 + 8 + len(value))  # total len (unused by parser)
    struct.pack_into("<I", d, 0x600 + 8, 0)  # crc placeholder
    d[0x600 + 12] = len(name)
    struct.pack_into("<I", d, 0x600 + 16, len(value))
    d[0x600 + 20:0x600 + 20 + len(name)] = name
    d[0x600 + 28:0x600 + 28 + len(value)] = value
    return bytes(d)


class DumpToTemplateTests(unittest.TestCase):
    def test_synthetic_dump(self):
        template = tpl.build_template(synthetic_dump())
        self.assertEqual(template["model"], "2MWESf")
        self.assertEqual(template["pins"]["19"], "Rel;1")
        self.assertEqual(template["pins"]["6"], "LED_n;1")
        self.assertEqual(template["pins"]["7"], "Btn;1")
        self.assertEqual(template["pins"]["20"], "BL0937CF;0")
        self.assertEqual(template["pins"]["21"], "BL0937CF1;0")
        self.assertEqual(template["pins"]["22"], "BL0937SEL;0")
        self.assertEqual(template["command"], "startDriver BL0937")

    def test_rom_dump_rejected(self):
        with self.assertRaises(ValueError):
            tpl.build_template(b"\x00" * 0x2000)


if __name__ == "__main__":
    unittest.main()
