#!/usr/bin/env python3
"""cozylife2obk - extract device configuration from a CozyLife/LN882H dump.

The CozyLife storage format is not fully reverse engineered yet. This tool is
the analysis engine around it:

1. scan a firmware dump for embedded JSON objects and Tuya-style {key:value}
   blobs;
2. normalise the known hardware keys (relay, button, status LED, BL0937, ...);
3. emit a machine-readable JSON report, a human readable report and OpenBeken
   console commands.

It already works on JSON storage blobs (for example a Tuya user_param_key
export) and on any binary that embeds such a blob. A CozyLife-specific parser
can be added once a full 2 MiB flash dump is available.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

VERSION = "0.1.0"

# Keys we understand from the Tuya/SmartLife-style parameter blob. CozyLife may
# use other names; they can be added to PIN_MAP later.
PIN_MAP: list[tuple[str, str | None, str, str | None, str, int | None]] = [
    # pin key, level key, role when level is "on", role when level is "off", function, channel
    ("rl1_pin", "rl1_lv", "Relay", "Relay_n", "relay", 1),
    ("bt1_pin", "bt1_lv", "Button", "Button_n", "button", 1),
    ("netled1_pin", "netled1_lv", "LED_WIFI", "LED_WIFI_n", "wifi_led", None),
    ("ele_pin", None, "BL0937_CF", None, "bl0937_cf", None),
    ("vi_pin", None, "BL0937_CF1", None, "bl0937_cf1", None),
    ("sel_pin_pin", "sel_pin_lv", "BL0937_SEL", "BL0937_SEL_n", "bl0937_sel", None),
]

KNOWN_PIN_KEYS = {entry[0] for entry in PIN_MAP}
KNOWN_META_KEYS = {"module", "em_sys_env", "chip_type", "jv", "ele_fun_en"}
KNOWN_KEYS = KNOWN_PIN_KEYS | KNOWN_META_KEYS | {"crc"}

# Only these fields are copied into the public report. Everything else (cloud
# credentials, tokens, SSIDs, keys) stays out of the output.
SAFE_CONFIG_KEYS = KNOWN_KEYS | {
    "over_vol",
    "lose_vol",
    "over_cur",
    "resistor",
    "vol_def",
    "net_trig",
    "reset_t",
    "ch_num",
    "ch1_stat",
    "ch_dpid1",
    "ch_cddpid1",
    "sel_pin_lv",
    "rl1_lv",
    "bt1_lv",
    "netled1_lv",
    "nety_led",
    "netn_led",
    "netled_reuse",
    "ffc_select",
}

GUI_ROLE_NAMES = {
    "Relay": "Rel",
    "Relay_n": "Rel_n",
    "Button": "Btn",
    "Button_n": "Btn_n",
    "LED_WIFI": "WifiLED",
    "LED_WIFI_n": "WifiLED_n",
    "BL0937_CF": "BL0937CF",
    "BL0937_CF1": "BL0937CF1",
    "BL0937_SEL": "BL0937SEL",
    "BL0937_SEL_n": "BL0937SEL_n",
}

PRINTABLE_RE = re.compile(rb"[\x20-\x7e]{16,}")
KV_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*:\s*("(?:[^"\\]|\\.)*"|[^,}]+)')


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_scalar(text: str) -> Any:
    text = text.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text[1:-1]
    low = text.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low == "null":
        return None
    try:
        return int(text, 0)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def json_candidates(data: bytes, min_size: int) -> list[dict[str, Any]]:
    """Find embedded JSON objects/arrays in a binary blob."""
    text = data.decode("latin-1")
    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    pos = 0
    attempts = 0
    while attempts < 20000:
        start = text.find("{", pos)
        if start < 0:
            break
        attempts += 1
        try:
            obj, end = decoder.raw_decode(text, start)
        except (json.JSONDecodeError, ValueError):
            pos = start + 1
            continue
        pos = end
        canon = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        if len(canon) < min_size or canon in seen:
            continue
        seen.add(canon)
        found.append({"type": "json", "offset": start, "data": obj})
    return found


def kv_candidates(data: bytes) -> list[dict[str, Any]]:
    """Find Tuya-style bare-key {a:1,b:2} blobs inside printable runs."""
    found: list[dict[str, Any]] = []
    for match in PRINTABLE_RE.finditer(data):
        run = match.group().decode("latin-1")
        start = 0
        while True:
            left = run.find("{", start)
            if left < 0:
                break
            right = run.find("}", left)
            if right < 0:
                break
            body = run[left : right + 1]
            pairs = KV_RE.findall(body)
            if len(pairs) >= 2:
                parsed = {key: parse_scalar(value) for key, value in pairs}
                found.append(
                    {
                        "type": "kv",
                        "offset": match.start() + left,
                        "keys": sorted(parsed),
                        "data": parsed,
                    }
                )
            start = right + 1
    return found


def find_param(obj: Any, depth: int = 0) -> tuple[dict[str, Any] | None, str | None]:
    """Return the most likely hardware parameter dict inside a decoded object."""
    if depth > 4:
        return None, None
    if isinstance(obj, dict):
        candidate = obj.get("user_param_key")
        if isinstance(candidate, dict):
            return candidate, "user_param_key"
        if any(key in obj for key in KNOWN_PIN_KEYS):
            return obj, "root"
        for key, value in obj.items():
            if isinstance(value, dict):
                result, path = find_param(value, depth + 1)
                if result is not None:
                    return result, f"{key}.{path}" if path else key
    elif isinstance(obj, list):
        for item in obj:
            result, path = find_param(item, depth + 1)
            if result is not None:
                return result, path
    return None, None


def score_param(param: dict[str, Any]) -> int:
    score = 0
    for key in param:
        if key in KNOWN_PIN_KEYS:
            score += 10
        elif key in KNOWN_META_KEYS:
            score += 5
        elif key == "crc":
            score += 1
    return score


def parse_pin(value: Any) -> tuple[int | None, str]:
    if isinstance(value, bool):
        return None, str(value)
    if isinstance(value, int):
        return value, f"P{value}"
    text = str(value).strip()
    match = re.fullmatch(r"(?i)(?:P|GPIO)?\s*(\d+)", text)
    if match:
        number = int(match.group(1))
        return number, f"P{number}"
    match = re.fullmatch(r"(?i)([AB])(\d+)", text)
    if match:
        number = int(match.group(2)) + (0 if match.group(1).upper() == "A" else 16)
        return number, f"{match.group(1).upper()}{match.group(2)}"
    return None, text


def soc_pin_name(index: int, platform: str) -> str:
    if platform == "LN882H":
        if 0 <= index <= 15:
            return f"A{index}"
        if 16 <= index <= 25:
            return f"B{index - 16}"
    return f"P{index}"


def platform_guess(module: Any, env: Any) -> tuple[str, str]:
    module_text = str(module).strip() if module is not None else ""
    env_text = str(env).strip() if env is not None else ""
    upper_module = module_text.upper()
    lower_env = env_text.lower()
    if upper_module == "CB2S":
        return "BK7231N", f"module {module_text}"
    if lower_env in ("bk7231n", "bk7231t", "bk7231u", "bk7238", "bk7252"):
        return lower_env.upper() if lower_env != "bk7231n" else "BK7231N", f"em_sys_env {env_text}"
    if lower_env == "ln882h":
        return "LN882H", f"em_sys_env {env_text}"
    if upper_module in ("LN-02", "WL2S", "WB02A", "LN-CB3S", "WL2H-U"):
        return "LN882H", f"module {module_text}"
    return "unknown", "no module/platform marker"


def build_pins(param: dict[str, Any], platform: str) -> list[dict[str, Any]]:
    pins: list[dict[str, Any]] = []
    if not param.get("ele_fun_en", 1):
        metering = False
    else:
        metering = True
    for pin_key, level_key, high_role, low_role, function, channel in PIN_MAP:
        if pin_key not in param:
            continue
        if function.startswith("bl0937") and not metering:
            continue
        index, raw_name = parse_pin(param[pin_key])
        if index is None:
            continue
        level = param.get(level_key) if level_key else None
        if level_key is None:
            role = high_role
        elif function == "button":
            # Button is active-low, Button_n is the inverted alternative.
            role = high_role if level == 0 else (low_role or high_role)
        elif function in ("wifi_led", "relay"):
            # level 0 means active-low for these outputs.
            role = high_role if level not in (0,) else (low_role or high_role)
        else:
            role = high_role if level == 1 else (low_role or high_role)
        pins.append(
            {
                "gpio": index,
                "pin_name": soc_pin_name(index, platform),
                "raw_pin": raw_name,
                "function": function,
                "role": role,
                "gui_role": GUI_ROLE_NAMES.get(role, role),
                "channel": channel,
                "source": f"{pin_key}={param[pin_key]}"
                + (f", {level_key}={level}" if level_key else ""),
            }
        )
    return pins


def obk_commands(pins: list[dict[str, Any]]) -> list[str]:
    commands: list[str] = []
    for pin in pins:
        commands.append(f"SetPinRole {pin['gpio']} {pin['role']}")
        if pin["channel"] is not None:
            commands.append(f"SetPinChannel {pin['gpio']} {pin['channel']}")
    return commands


def safe_config(param: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in param.items() if key in SAFE_CONFIG_KEYS}


def candidate_keys(candidate: dict[str, Any]) -> list[str]:
    if "keys" in candidate:
        return list(candidate["keys"])
    data = candidate.get("data")
    keys: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            keys.append(key)
            if isinstance(value, dict):
                keys.extend(f"{key}.{sub}" for sub in value)
    return keys


def detect_rom(data: bytes) -> dict[str, Any] | None:
    """Heuristic for a small ARM Cortex-M boot ROM image (e.g. LN882H)."""
    if len(data) < 8 or len(data) > 0x40000:
        return None
    initial_sp = int.from_bytes(data[0:4], "little")
    reset = int.from_bytes(data[4:8], "little")
    if not (0x20000000 <= initial_sp <= 0x20080000):
        return None
    if not (reset & 1) or reset >= len(data):
        return None
    markers = [marker.decode() for marker in (b"version", b"reboot", b"boot") if marker in data]
    if len(markers) < 2:
        return None
    return {
        "kind": "arm-cortex-m-boot-rom",
        "size": len(data),
        "initial_sp": hex(initial_sp),
        "reset_vector": hex(reset),
        "markers": markers,
        "note": "Boot ROM contains chip, boot protocol and flash-driver code, "
        "not product pin mapping.",
    }


def analyze(data: bytes, source: str, min_json_size: int = 32) -> dict[str, Any]:
    if source.lower().endswith(".json"):
        try:
            parsed = json.loads(data.decode("utf-8"))
            candidates = [{"type": "json-file", "offset": 0, "data": parsed}]
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return {
                "tool": {"name": "cozylife2obk", "version": VERSION},
                "source": {"path": source, "size": len(data), "sha256": sha256(data)},
                "status": "invalid_json",
                "error": str(exc),
            }
    else:
        candidates = json_candidates(data, min_json_size) + kv_candidates(data)

    best: dict[str, Any] | None = None
    best_param: dict[str, Any] | None = None
    best_score = -1
    best_path: str | None = None
    for candidate in candidates:
        param, path = find_param(candidate.get("data"))
        if param is None:
            continue
        score = score_param(param)
        if score > best_score:
            best = candidate
            best_param = param
            best_score = score
            best_path = path

    evidence = [
        {
            "type": candidate["type"],
            "offset": candidate["offset"],
            "offset_hex": hex(candidate["offset"]),
            "keys": candidate_keys(candidate)[:40],
        }
        for candidate in candidates[:20]
    ]

    if best is None or best_param is None:
        rom = detect_rom(data)
        if rom is not None:
            return {
                "tool": {"name": "cozylife2obk", "version": VERSION},
                "source": {"path": source, "size": len(data), "sha256": sha256(data)},
                "status": "rom_only",
                "rom": rom,
                "evidence": evidence,
                "warnings": [
                    "Input looks like a boot ROM, not the application firmware. "
                    "Relay/button/LED/metering mapping lives in the 2 MiB flash dump."
                ],
            }
        return {
            "tool": {"name": "cozylife2obk", "version": VERSION},
            "source": {"path": source, "size": len(data), "sha256": sha256(data)},
            "status": "no_config_found",
            "evidence": evidence,
            "warnings": [
                "No known hardware parameter blob found. A full flash dump is "
                "required to reverse engineer the CozyLife storage format."
            ],
        }

    module = best_param.get("module")
    env = best_param.get("em_sys_env")
    if module is None and isinstance(best.get("data"), dict):
        module = best["data"].get("module")
    if env is None and isinstance(best.get("data"), dict):
        env = best["data"].get("em_sys_env")
    platform, platform_reason = platform_guess(module, env)
    pins = build_pins(best_param, platform)
    commands = obk_commands(pins)

    warnings: list[str] = []
    if platform == "unknown":
        warnings.append("Platform/module not recognised; OBK pin names may be wrong.")
    if not pins:
        warnings.append("Parameter blob found, but no known pin keys were mapped.")
    warnings.append(
        "Raw firmware dumps may contain cloud credentials. Only the shareable "
        "report is written by this tool; do not publish the raw dump."
    )

    return {
        "tool": {"name": "cozylife2obk", "version": VERSION},
        "source": {"path": source, "size": len(data), "sha256": sha256(data)},
        "status": "ok",
        "device": {
            "module": module,
            "platform": platform,
            "platform_reason": platform_reason,
            "chip_type": best_param.get("chip_type"),
            "firmware": best_param.get("jv"),
        },
        "config": safe_config(best_param),
        "pins": pins,
        "obk": {"commands": commands},
        "evidence": {
            "container": best_path,
            "blob_type": best.get("type"),
            "offset": best.get("offset"),
            "offset_hex": hex(best.get("offset") or 0),
            "candidates": evidence,
        },
        "warnings": warnings,
    }


def format_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    if report.get("status") == "rom_only":
        rom = report["rom"]
        lines.append("Input detected as a boot ROM, not the application firmware.")
        lines.append(f"- kind: {rom['kind']}")
        lines.append(f"- size: {rom['size']} bytes")
        lines.append(f"- initial SP: {rom['initial_sp']}")
        lines.append(f"- reset vector: {rom['reset_vector']}")
        lines.append(f"- markers: {', '.join(rom['markers'])}")
        lines.append("")
        lines.append("What can be read from ROM: chip info, boot/download protocol, flash driver.")
        lines.append("What is NOT in ROM: relay/button/LED/metering mapping (that is in the 2 MiB flash).")
        lines.append("Please attach a full 2 MiB flash dump for hardware mapping.")
        return "\n".join(lines) + "\n"
    if report.get("status") != "ok":
        lines.append("Device configuration could not be extracted.")
        lines.append(f"Status: {report.get('status')}")
        for item in report.get("evidence", [])[:10]:
            lines.append(
                f"- {item['type']} blob at {item['offset']} ({item['offset_hex']}): "
                f"{', '.join(item['keys'][:10])}"
            )
        for warning in report.get("warnings", []):
            lines.append(f"Warning: {warning}")
        return "\n".join(lines) + "\n"

    device = report["device"]
    lines.append("Device configuration, as extracted from CozyLife:")
    if report["pins"]:
        for pin in report["pins"]:
            label = pin["function"].replace("_", " ").title()
            channel = f" (channel {pin['channel']})" if pin["channel"] is not None else ""
            lines.append(f"- {label} on {pin['pin_name']}{channel}  [{pin['role']}]")
    else:
        lines.append("- no hardware pin mapping found")

    module = device.get("module")
    platform = device.get("platform")
    if module:
        lines.append(
            f"Device seems to be using {module} module, which is using {platform}."
        )
    elif platform and platform != "unknown":
        lines.append(f"Device platform detected as {platform}.")
    else:
        lines.append("Device module/platform could not be identified.")

    lines.append(
        f"Device internal platform - {platform}, equals {platform}."
        if platform
        else "Device internal platform - unknown."
    )
    offset = report["evidence"].get("offset")
    if offset is not None:
        lines.append(f"And the CozyLife section starts at {offset} ({hex(offset)})")
    lines.append("")
    lines.append("OpenBeken commands:")
    lines.extend(report["obk"]["commands"] or ["# (none)"])
    if report.get("warnings"):
        lines.append("")
        for warning in report["warnings"]:
            lines.append(f"# Warning: {warning}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract CozyLife/LN882H hardware config and generate an OpenBeken report."
    )
    parser.add_argument("input", help="firmware dump (.bin) or extracted storage (.json)")
    parser.add_argument("-o", "--out-dir", default="cozylife-report", help="output directory")
    parser.add_argument(
        "--min-json-size",
        type=int,
        default=32,
        help="minimum embedded JSON size in bytes (default: 32)",
    )
    args = parser.parse_args(argv)

    path = Path(args.input)
    if not path.is_file():
        parser.error(f"input not found: {path}")
    data = path.read_bytes()
    report = analyze(data, str(path), args.min_json_size)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    text = format_report(report)
    (out_dir / "report.txt").write_text(text, encoding="utf-8")
    commands = report.get("obk", {}).get("commands", [])
    (out_dir / "obk.txt").write_text("\n".join(commands) + ("\n" if commands else ""), encoding="utf-8")

    print(text, end="")
    print(f"\n[+] written: {out_dir/'report.json'}, {out_dir/'report.txt'}, {out_dir/'obk.txt'}")
    return 0 if report.get("status") == "ok" else 2


if __name__ == "__main__":
    sys.exit(main())
