import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cozylife2obk as c2o  # noqa: E402


PARAM = {
    "sel_pin_pin": 24,
    "rl1_lv": 1,
    "bt1_pin": 10,
    "netled1_lv": 0,
    "vi_pin": 6,
    "over_cur": 17000,
    "bt1_lv": 0,
    "netled1_pin": 8,
    "lose_vol": 90,
    "over_vol": 265,
    "module": "CB2S",
    "ele_pin": 7,
    "ele_fun_en": 1,
    "rl1_pin": 26,
    "sel_pin_lv": 1,
    "crc": 35,
}


class CozyLife2ObkTests(unittest.TestCase):
    def test_json_storage_blob(self):
        blob = {
            "user_param_key": PARAM,
            "gw_bi": {"psk_key": "SECRET-PSK", "auth_key": "SECRET-AUTH"},
            "gw_ai": {"key": "SECRET-CLOUD"},
        }
        report = c2o.analyze(json.dumps(blob).encode(), "storage.json")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["device"]["platform"], "BK7231N")
        self.assertEqual(len(report["pins"]), 6)
        self.assertIn("SetPinRole 26 Relay", report["obk"]["commands"])
        self.assertIn("SetPinChannel 10 1", report["obk"]["commands"])
        dumped = json.dumps(report)
        self.assertNotIn("SECRET", dumped)

    def test_embedded_json_in_binary(self):
        blob = {"user_param_key": PARAM}
        payload = json.dumps(blob).encode()
        data = b"\x00" * 100 + payload + b"\xff" * 100
        report = c2o.analyze(data, "dump.bin")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["evidence"]["offset"], 100)

    def test_bare_key_value_blob(self):
        text = (
            "{rl1_pin:26,rl1_lv:1,bt1_pin:10,bt1_lv:0,netled1_pin:8,"
            "netled1_lv:0,ele_pin:7,vi_pin:6,sel_pin_pin:24,sel_pin_lv:1,"
            "module:CB2S,ele_fun_en:1}"
        )
        data = b"\x00" * 16 + text.encode() + b"\x00" * 16
        report = c2o.analyze(data, "dump.bin")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(len(report["pins"]), 6)

    def test_no_config_found(self):
        report = c2o.analyze(bytes(range(256)) * 8, "random.bin")
        self.assertEqual(report["status"], "no_config_found")

    def test_rom_only_detection(self):
        data = bytearray(0x20000)
        data[0:4] = (0x20040000).to_bytes(4, "little")
        data[4:8] = (0x101).to_bytes(4, "little")
        data[0x200:0x210] = b"version\x00reboot\x00"
        report = c2o.analyze(bytes(data), "boot-rom.bin")
        self.assertEqual(report["status"], "rom_only")
        self.assertEqual(report["rom"]["kind"], "arm-cortex-m-boot-rom")

    def test_large_dump_not_misdetected_as_rom(self):
        data = bytearray(0x200000)
        data[0:4] = (0x20040000).to_bytes(4, "little")
        data[4:8] = (0x101).to_bytes(4, "little")
        data[0x200:0x210] = b"version\x00reboot\x00"
        report = c2o.analyze(bytes(data), "full-dump.bin")
        self.assertEqual(report["status"], "no_config_found")

    def test_polarity(self):
        param = {
            "rl1_pin": 26,
            "rl1_lv": 0,
            "bt1_pin": 10,
            "bt1_lv": 1,
            "netled1_pin": 8,
            "netled1_lv": 1,
            "sel_pin_pin": 24,
            "sel_pin_lv": 0,
            "ele_pin": 7,
            "vi_pin": 6,
            "ele_fun_en": 1,
        }
        pins = {pin["function"]: pin["role"] for pin in c2o.build_pins(param, "BK7231N")}
        self.assertEqual(pins["relay"], "Relay_n")
        self.assertEqual(pins["button"], "Button_n")
        self.assertEqual(pins["wifi_led"], "LED_WIFI")
        self.assertEqual(pins["bl0937_sel"], "BL0937_SEL_n")

    def test_ln882h_pin_names(self):
        self.assertEqual(c2o.soc_pin_name(2, "LN882H"), "A2")
        self.assertEqual(c2o.soc_pin_name(16, "LN882H"), "B0")
        self.assertEqual(c2o.soc_pin_name(26, "BK7231N"), "P26")


if __name__ == "__main__":
    unittest.main()
