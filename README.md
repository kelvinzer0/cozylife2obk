# cozylife2obk

[![tests](https://github.com/kelvinzer0/cozylife2obk/actions/workflows/tests.yml/badge.svg)](https://github.com/kelvinzer0/cozylife2obk/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

Extract hardware configuration from **CozyLife / LN882H** firmware dumps and
turn it into an **OpenBeken (OBK)** pin report.

## Why?

CozyLife firmware is not Tuya SmartLife. A full 2 MiB flash dump has been
analyzed: the hardware pins are not stored as JSON, they are embedded in the
application code as Thumb patterns (a `.data` pin table plus a stack metering
struct). What is known so far:

- `readResult_LN882H_ROM_*.bin` from the flasher is the on-chip **boot ROM**,
  not the application firmware;
- product configuration (relay, button, LED, metering) lives in the **2 MiB
  flash**;
- the OpenBeken config sector for LN882H is **`0x1FF000`**;
- OpenBeken LN882H GPIO indices: `A0..A15 = 0..15`, `B0..B9 = 16..25`.

Two tools cover this: `cozylife2obk.py` (generic JSON/key-value reports) and
`dump_to_obk_template.py` (pattern-based extraction from a full flash dump).

## Features

- Accepts a `.bin` firmware dump or an extracted JSON storage blob.
- Detects boot-ROM-only dumps and explains what can and cannot be extracted
  from them (instead of a bare "no config found").
- Scans binaries for embedded JSON and `{a:1,b:2}` key-value blobs.
- Maps known pins:
  - `rl1_pin` / `rl1_lv` -> `Relay` / `Relay_n` (channel 1)
  - `bt1_pin` / `bt1_lv` -> `Button` / `Button_n` (channel 1)
  - `netled1_pin` / `netled1_lv` -> `LED_WIFI` / `LED_WIFI_n`
  - `ele_pin` -> `BL0937_CF`
  - `vi_pin` -> `BL0937_CF1`
  - `sel_pin_pin` / `sel_pin_lv` -> `BL0937_SEL` / `BL0937_SEL_n`
- Writes `report.json`, `report.txt`, and `obk.txt` (OpenBeken console commands).
- Pattern-based extractor (`dump_to_obk_template.py`) recovers CozyLife pins
  directly from Thumb code patterns and emits an OpenBeken device template.
- Sensitive fields (keys, tokens, passwords, SSIDs, UUIDs) are never copied to
  the report.

## Quick start

```bash
git clone https://github.com/kelvinzer0/cozylife2obk
cd cozylife2obk

# analyze a binary dump
python3 cozylife2obk.py firmware.bin -o report

# or an already extracted JSON storage blob
python3 cozylife2obk.py storage.json -o report

cat report/report.txt
cat report/obk.txt

# or extract a CozyLife device template directly from a full flash dump
python3 dump_to_obk_template.py readResult_LN882H_QIO_xxx.bin -o template.json
```

Install it as a command (optional):

```bash
pipx install .
cozylife2obk firmware.bin -o report
```

Exit code: `0` when a configuration was found, `2` when no known config was
detected.

## Automatic analysis from a GitHub issue (CI)

The repository ships `.github/workflows/analyze-firmware.yml`:

1. Open a new issue with the **Firmware dump analysis** template.
2. Attach a firmware dump (`.bin`, `.json`, `.dump`, `.fw`, `.img`, or `.zip`).
3. GitHub Actions downloads the attachment, runs `cozylife2obk`, and replies to
   the issue with the report and OpenBeken commands.

CI does not keep the firmware; it is only processed on an ephemeral runner.
Limits: 32 MiB download, 64 MiB / 32 members for zip files, 10 minute job
timeout. Do not attach a dump containing credentials you want to keep private.

## Supported input

| Input | Supported | Notes |
|---|---|---|
| `.bin` / `.dump` / `.fw` / `.img` | yes | scans embedded JSON and `{key:value}` |
| `.json` | yes | already extracted storage |
| `.zip` | yes (via CI) | extracted safely, path traversal rejected |

## Example report

```text
Device configuration, as extracted from CozyLife:
- Relay on P26 (channel 1)  [Relay]
- Button on P10 (channel 1)  [Button]
- Wifi Led on P8  [LED_WIFI_n]
- Bl0937 Cf on P7  [BL0937_CF]
- Bl0937 Cf1 on P6  [BL0937_CF1]
- Bl0937 Sel on P24  [BL0937_SEL]
Device seems to be using CB2S module, which is using BK7231N.
Device internal platform - BK7231N, equals BK7231N.
And the CozyLife section starts at 1916929 (0x1d4001)

OpenBeken commands:
SetPinRole 26 Relay
SetPinChannel 26 1
SetPinRole 10 Button
SetPinChannel 10 1
SetPinRole 8 LED_WIFI_n
SetPinRole 7 BL0937_CF
SetPinRole 6 BL0937_CF1
SetPinRole 24 BL0937_SEL
```

## JSON output

`report.json` looks like this:

```json
{
  "tool": {"name": "cozylife2obk", "version": "0.1.0"},
  "source": {"path": "firmware.bin", "size": 2097152, "sha256": "..."},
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

## Pattern-based template extractor

`dump_to_obk_template.py` searches a full flash dump for the Thumb patterns
that embed the pin configuration, and writes an OpenBeken device template
JSON (the format used by device template lists):

```bash
python3 dump_to_obk_template.py readResult_LN882H_QIO_xxx.bin -o template.json
python3 dump_to_obk_template.py readResult_LN882H_QIO_xxx.zip -o template.json
```

Example output for the CozyLife plug (PID `2MWESf`):

```text
  A6 (pin  6) -> LED_n;1
  A7 (pin  7) -> Btn;1
  B3 (pin 19) -> Rel;1
  B4 (pin 20) -> BL0937CF;0
  B5 (pin 21) -> BL0937CF1;0
  B6 (pin 22) -> BL0937SEL;0
```

Notes:

- Input must be a full flash dump (`.bin` or `.zip` containing one). Boot-ROM
  only dumps are rejected.
- The switch pattern reads `{relay, relay_high, led, led_high, button}` from
  the `.data` image; the metering pattern reads `{kind, CF, CF1, SEL}` from a
  stack struct (`kind` 1 = BL0937, 0 = HLW8012).
- Voltage/current/power metering therefore comes from the BL0937 pulse pins,
  not from an ADC pin. Calibrate afterwards with `VoltageSet`/`CurrentSet`/
  `PowerSet` in OpenBeken.
- Tested on a single-relay CozyLife plug firmware (PID `2MWESf`). Other
  firmwares may not match these patterns.

## Repository layout

```text
cozylife2obk.py                 CLI converter
dump_to_obk_template.py       pattern-based template extractor
issue_dump.py                   issue-attachment downloader/validator
tests/test_cozylife2obk.py      parser + mapping tests
tests/test_dump_to_template.py  pattern extractor tests
tests/test_issue_dump.py        URL/zip safety tests
.github/workflows/tests.yml     unit test CI
.github/workflows/analyze-firmware.yml  issue-triggered analysis
.github/ISSUE_TEMPLATE/         firmware upload template
```

## Development

```bash
python3 -m unittest discover -s tests -v
```

No external dependencies; Python 3.10+ is enough.

## Status & roadmap

- [x] Scan JSON / bare key-value blobs from binaries.
- [x] Basic pin mapping + JSON/text report + OBK commands.
- [x] Issue-driven CI analysis.
- [x] Full CozyLife LN882H flash dump (2 MiB) obtained and analyzed
  (kept local - it contains WiFi/cloud credentials).
- [x] EasyFlash KV extraction (`dh_pid` and friends) in the template extractor.
- [x] GPIO / metering pin extraction from Thumb patterns in the firmware.
- [ ] Physical validation of the relay/LED assignment on a real device.
- [ ] Inject OpenBeken config into sector `0x1FF000`.

## Security

See [SECURITY.md](SECURITY.md). In short: raw dumps may contain cloud
credentials; this tool redacts its report, but do not publish the raw dump.

## License

MIT - see [LICENSE](LICENSE).
