# cozylife2obk

Alat bantu untuk mengekstrak konfigurasi hardware dari dump firmware
CozyLife/LN882H dan mengubahnya menjadi report + konfigurasi OpenBeken.

> **Status: alpha / analysis engine.**
> Format storage CozyLife belum di-reverse engineer. Yang sudah berfungsi:
> ekstraksi blob JSON dan `{key:value}` dari dump binary, normalisasi pin yang
> sudah dikenal (relay, tombol, LED, BL0937), report JSON/teks, dan perintah
> OpenBeken. Parser spesifik CozyLife bisa ditambahkan setelah ada dump flash
> penuh 2 MiB.

## Kenapa belum bisa langsung mem-parse CozyLife?

File `readResult_LN882H_ROM_*.bin` dari GUI flasher adalah **boot ROM**
(on-chip), bukan firmware aplikasi. Konfigurasi produk (relay, tombol, LED,
metering) ada di **flash 2 MiB**. Tanpa dump flash penuh, mapping hardware
CozyLife tidak bisa ditentukan secara pasti.

## Fitur

- Input dump `.bin` atau JSON storage yang sudah diekstrak.
- Scan otomatis blob JSON dan format Tuya-style `{a:1,b:2}` di dalam binary.
- Mapping pin yang dikenal:
  - `rl1_pin` / `rl1_lv` -> `Relay` / `Relay_n` (channel 1)
  - `bt1_pin` / `bt1_lv` -> `Button` / `Button_n` (channel 1)
  - `netled1_pin` / `netled1_lv` -> `LED_WIFI` / `LED_WIFI_n`
  - `ele_pin` -> `BL0937_CF`
  - `vi_pin` -> `BL0937_CF1`
  - `sel_pin_pin` / `sel_pin_lv` -> `BL0937_SEL` / `BL0937_SEL_n`
- Report JSON, report teks, dan `obk.txt` berisi perintah console OpenBeken.
- Field sensitif (key, token, password, SSID, UUID) tidak dimasukkan ke report.

## Pemakaian

```bash
# dump binary
python3 cozylife2obk.py cozylife-ln/ln-stock.bin -o cozylife-ln/report

# JSON storage hasil ekstraksi
python3 cozylife2obk.py storage.json -o cozylife-ln/report

# lihat hasil
cat cozylife-ln/report/report.txt
cat cozylife-ln/report/obk.txt
```

Exit code: `0` jika config ditemukan, `2` jika tidak ada config yang dikenal.

## Output

`report.json` berisi:

```json
{
  "tool": {"name": "cozylife2obk", "version": "0.1.0"},
  "source": {"path": "...", "size": 2097152, "sha256": "..."},
  "status": "ok",
  "device": {"module": "CB2S", "platform": "BK7231N", "firmware": "1.0.7"},
  "config": {"rl1_pin": 26, "bt1_pin": 10},
  "pins": [
    {"gpio": 26, "pin_name": "P26", "role": "Relay", "gui_role": "Rel", "channel": 1}
  ],
  "obk": {"commands": ["SetPinRole 26 Relay", "SetPinChannel 26 1"]},
  "evidence": {"container": "user_param_key", "offset": 1916929},
  "warnings": []
}
```

`report.txt` meniru gaya report flasher:

```text
Device configuration, as extracted from CozyLife:
- Relay on P26 (channel 1)  [Relay]
- Button on P10 (channel 1)  [Button]
Device seems to be using CB2S module, which is using BK7231N.
Device internal platform - BK7231N, equals BK7231N.
And the CozyLife section starts at 1916929 (0x1d4001)
```

## Test

```bash
python3 -m unittest discover -s tests -v
```

## Roadmap

- [ ] Dump flash penuh CozyLife LN882H (2 MiB).
- [ ] Identifikasi format storage CozyLife (JSON, KV, EasyFlash, dsb).
- [ ] Ekstraksi tabel GPIO / init peripheral dari firmware app.
- [ ] Profil perangkat CozyLife (relay, tombol, LED, metering).
- [ ] Validasi mapping dengan test fisik.
- [ ] Inject config OpenBeken ke sector `0x1FF000` (LN882H).

## Keamanan

Dump firmware mentah bisa berisi kredensial cloud (UUID, PSK, token, WiFi).
Tool ini hanya menulis field yang aman ke report, tetapi **jangan publikasikan
dump mentahnya**.
