#!/usr/bin/env python3
"""
cozylife2obk.py - buat template pin OpenBeken dari dump flash CozyLife (LN882H).

Pemakaian:
    python cozylife2obk.py dump.bin
    python cozylife2obk.py readResult_LN882H_xxx.zip -o template.json

Tanpa library tambahan (Python 3.8+). Pin CozyLife tertanam di kode firmware,
jadi skrip ini mencari pola instruksi ARM Thumb. Baru diuji pada satu firmware
colokan 1 relay (PID 2MWESf). Firmware lain bisa saja tidak cocok polanya.
"""
import argparse
import json
import re
import struct
import sys
import zipfile

RAM_BASE = 0x20000000
XIP_BASE = 0x10000000
NO_PIN = 0xFF


def pin_name(n):
    """Nomor pin OBK ke nama LN882H: 0-15 = A0-A15, 16-25 = B0-B9."""
    return f"A{n}" if n < 16 else f"B{n - 16}"


def load_dump(path):
    if not zipfile.is_zipfile(path):
        with open(path, "rb") as f:
            return f.read()
    with zipfile.ZipFile(path) as z:
        bins = [n for n in z.namelist() if n.lower().endswith(".bin")]
        if not bins:
            raise ValueError("tidak ada file .bin di dalam zip")
        return z.read(bins[0])


def find_data_image(d):
    """
    Kode startup menyimpan tiga konstanta berurutan:
    awal .data (RAM), akhir .data (RAM), sumber salinan (flash).
    """
    for m in re.finditer(re.escape(struct.pack("<I", RAM_BASE)), d):
        o = m.start()
        if o % 4 or o + 12 > len(d):
            continue
        _, end, src = struct.unpack_from("<III", d, o)
        if RAM_BASE < end < RAM_BASE + 0x20000 and XIP_BASE < src < XIP_BASE + len(d):
            return end, src - XIP_BASE
    raise ValueError("tabel .data tidak ditemukan (ini dump flash, bukan ROM?)")


def find_switch_config(d):
    """
    Init relay: ldr r4,=cfg ; movs r2,#3 ; movs r1,#1 ; ldrb r0,[r4] ; bl
    cfg = {relay, relay_aktif_high, led, led_aktif_high, tombol}
    """
    data_end, data_off = find_data_image(d)
    found = set()
    for m in re.finditer(rb"(?s).\x4c\x03\x22\x01\x21\x20\x78", d):
        o = m.start()
        if o % 2:
            continue
        literal = ((o + 4) & ~3) + d[o] * 4
        if literal + 4 > len(d):
            continue
        addr = struct.unpack_from("<I", d, literal)[0]
        if not RAM_BASE <= addr <= data_end - 5:
            continue
        start = data_off + addr - RAM_BASE
        cfg = d[start:start + 5]
        if len(cfg) == 5 and all(p <= 25 or p == NO_PIN for p in cfg[0::2]):
            found.add(bytes(cfg))
    if len(found) > 1:
        raise ValueError("lebih dari satu konfigurasi relay, perlu cek manual")
    return found.pop() if found else None


def find_meter_config(d):
    """
    Struct di stack: movs r3,#tipe ; strb.w r3,[sp,#N]
    lalu CF, CF1, SEL di [sp,#N+4..N+6].
    tipe 1 = BL0937, tipe 0 = HLW8012.
    """
    store = rb"(.)\x23\x8d\xf8(.)\x30"
    found = set()
    for m in re.finditer(store * 4, d, re.DOTALL):
        kind, n, cf, n1, cf1, n2, sel, n3 = (g[0] for g in m.groups())
        if (kind in (0, 1) and (n1, n2, n3) == (n + 4, n + 5, n + 6)
                and len({cf, cf1, sel}) == 3 and max(cf, cf1, sel) <= 25):
            found.add((kind, cf, cf1, sel))
    if len(found) > 1:
        raise ValueError("lebih dari satu konfigurasi meter, perlu cek manual")
    return found.pop() if found else None


def find_pid(d):
    """Baca dh_pid dari EasyFlash (entri terakhir yang dipakai)."""
    pid = None
    for m in re.finditer(rb"KV40", d):
        o = m.start()
        if o + 20 > len(d):
            continue
        name_len = d[o + 12]
        value_len = struct.unpack_from("<I", d, o + 16)[0]
        if d[o + 20:o + 20 + name_len] != b"dh_pid" or value_len > 32:
            continue
        v = o + 20 + ((name_len + 3) & ~3)
        text = d[v:v + value_len].split(b"\0")[0]
        if re.fullmatch(rb"[A-Za-z0-9]+", text):
            pid = text.decode()
    return pid


def build_template(d):
    switch = find_switch_config(d)
    meter = find_meter_config(d)
    if switch is None and meter is None:
        raise ValueError("pola pin tidak ditemukan, firmware ini perlu analisis manual")

    pins = {}

    def add(pin, role):
        if pin == NO_PIN:
            return
        if pin in pins:
            print(f"PERINGATAN: pin {pin_name(pin)} dipakai dua kali", file=sys.stderr)
        pins[pin] = role

    if switch:
        relay, relay_high, led, led_high, button = switch
        add(relay, "Rel;1" if relay_high else "Rel_n;1")
        add(led, "LED;1" if led_high else "LED_n;1")
        add(button, "Btn;1")
    else:
        print("PERINGATAN: relay/LED/tombol tidak ditemukan", file=sys.stderr)

    if meter:
        kind, cf, cf1, sel = meter
        add(cf, "BL0937CF;0")
        add(cf1, "BL0937CF1;0")
        # HLW8012 memakai polaritas SEL kebalikan BL0937
        add(sel, "BL0937SEL;0" if kind == 1 else "BL0937SEL_n;0")

    pid = find_pid(d) or "unknown"
    return {
        "vendor": "CozyLife",
        "bDetailed": "0",
        "name": f"CozyLife LN882H (PID {pid})",
        "model": pid,
        "chip": "LN882H",
        "board": "unknown",
        "flags": "0",
        "keywords": ["CozyLife", "LN882H"],
        "pins": {str(p): pins[p] for p in sorted(pins)},
        "command": "startDriver BL0937" if meter else "",
        "image": "",
        "wiki": "",
    }


def main():
    ap = argparse.ArgumentParser(description="Dump CozyLife LN882H ke template OpenBeken")
    ap.add_argument("dump", help="file .bin atau .zip hasil baca flash (bukan ROM)")
    ap.add_argument("-o", "--output", default="obk_template.json")
    args = ap.parse_args()

    try:
        template = build_template(load_dump(args.dump))
    except (OSError, ValueError) as e:
        sys.exit(f"GAGAL: {e}")

    for pin, role in template["pins"].items():
        print(f"{pin_name(int(pin)):>4} (pin {pin:>2}) -> {role}")

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(template, f, indent=2)
    print(f"Tersimpan: {args.output}")


if __name__ == "__main__":
    main()
