#!/usr/bin/env python3
import argparse
import base64
import glob
import hashlib
import hmac
import json
import math
import os
import platform
import random
import re
import secrets
import shutil
import string
import struct
import subprocess
import sys
import time

DEFAULTS = {
    "library_dir": "captures",
    "demo_seed": 1337,
    "subghz": {
        "frequencies_hz": [315000000, 433920000, 868350000, 915000000],
        "legal_note": "Transmit only on bands and power levels legal in your country, and only to devices you own.",
        "pulse_tolerance": 0.45
    },
    "hardware": {
        "scan_timeout_sec": 4,
        "modules": {
            "subghz": {"label": "Sub-GHz", "needs": "ANTENNA", "part": "CC1101 module + 433 MHz antenna (or 868/915 MHz) wired to an ESP32/Arduino running firmware/ from this repo", "price": "8-15 EUR", "match": ["cc1101", "subghz", "rf bridge", "esp32", "arduino", "cp210", "ch340"], "demo": True},
            "spectrum": {"label": "Spectrum (receive only)", "needs": "ANTENNA", "part": "RTL-SDR dongle + telescopic antenna", "price": "25-35 EUR", "match": ["rtl2838", "rtl-sdr", "realtek semiconductor corp. rtl"], "demo": True},
            "nfc": {"label": "NFC 13.56 MHz", "needs": "ADAPTER", "part": "PN532 NFC reader module (USB-UART or I2C)", "price": "8-14 EUR", "match": ["pn532", "acr122", "acr125"], "demo": True},
            "rfid": {"label": "RFID 125 kHz", "needs": "ANTENNA", "part": "RDM6300 125 kHz reader + coil antenna", "price": "5-9 EUR", "match": ["rdm6300", "em4100 reader"], "demo": True},
            "infrared": {"label": "Infrared", "needs": "ADAPTER", "part": "IR LED (+ TSOP38238 receiver for learning) on the ESP32/Arduino bridge from firmware/", "price": "3-8 EUR", "match": ["ir blaster", "tsop", "infrared transceiver"], "demo": True},
            "ibutton": {"label": "iButton", "needs": "ADAPTER", "part": "DS9490R USB iButton adapter or probe + DS2401 reader", "price": "10-25 EUR", "match": ["ds9490", "ibutton", "dallas usb"], "demo": True},
            "gpio": {"label": "GPIO / UART / I2C / SPI", "needs": "ADAPTER", "part": "USB-UART adapter (CP2102/CH340/FT232) or Raspberry Pi Pico / ESP32 dev board", "price": "3-10 EUR", "match": ["cp210", "ch340", "ch341", "ft232", "usb-serial", "usb serial"], "demo": True},
            "badusb": {"label": "BadUSB", "needs": "ADAPTER", "part": "None for dry-run on this PC. Real HID injection needs a board with native USB HID (RP2040 / Arduino Pro Micro / ESP32-S3)", "price": "5-12 EUR", "match": ["rp2040", "pro micro", "esp32-s3"], "demo": True},
            "bluetooth": {"label": "Bluetooth LE", "needs": "ANTENNA", "part": "Built-in Bluetooth or USB BLE dongle; ESP32 dev board for raw advertisement work", "price": "0-10 EUR", "match": ["bluetooth", "esp32"], "demo": True},
            "wifi": {"label": "WiFi", "needs": "ANTENNA", "part": "Built-in WiFi card for scanning; ESP32 dev board for raw 802.11 work", "price": "0-10 EUR", "match": ["wireless", "802.11", "esp32", "wlan"], "demo": True}
        }
    },
    "nfc": {"default_keys": ["FFFFFFFFFFFF", "A0A1A2A3A4A5", "D3F7D3F7D3F7", "000000000000", "B0B1B2B3B4B5"]},
    "badusb": {"type_delay_ms": 12, "allowed_commands": ["REM", "STRING", "STRINGLN", "DELAY", "ENTER", "TAB", "ESC", "GUI", "WINDOWS", "CTRL", "CONTROL", "ALT", "SHIFT", "UP", "DOWN", "LEFT", "RIGHT", "SPACE", "BACKSPACE", "DELETE", "HOME", "END", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12", "REPEAT", "DEFAULT_DELAY", "DEFAULTDELAY"]},
    "totp": {"digits": 6, "period": 30, "algorithm": "sha1"},
    "password": {"length": 20, "symbols": "!@#$%^&*()-_=+[]{}"},
    "bridge": {
        "port": "auto",
        "baud": 115200,
        "timeout_sec": 3,
        "capture_timeout_sec": 30,
        "chunk_timings": 64,
        "match": ["cp210", "ch340", "ch341", "ft232", "usb-serial", "usb serial", "esp32", "arduino", "cc1101", "rf bridge"],
        "confirm_before_tx": True,
        "remember_tx_confirm": True,
        "tx_confirm_file": ".killsis_tx_confirmed",
        "tx_band_mode": "block",
        "allowed_tx_bands_hz": [[433050000, 434790000], [868000000, 868600000], [869700000, 870000000]],
        "repeat": 3,
        "gap_ms": 120
    }
}

def load_cfg(path=None):
    cfg = json.loads(json.dumps(DEFAULTS))
    p = path or os.environ.get("KILLSIS_FLIPPER_CONFIG") or "config.json"
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            user = json.load(f)
        merge(cfg, user)
    return cfg

def merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            merge(dst[k], v)
        else:
            dst[k] = v
    return dst

def banner(mod, cfg, ready):
    info = cfg["hardware"]["modules"][mod]
    if ready:
        return "[READY] " + info["label"] + " hardware detected."
    return ("=" * 64 + "\nNEEDS " + info["needs"] + ": " + info["label"] +
            "\nRequired: " + info["part"] + "  (~" + info["price"] + ")" +
            "\nNo matching hardware found. Running in DEMO / SIMULATION mode." +
            "\nAnalyzers and file tools still work on captures.\n" + "=" * 64)

def run_cmd(cmd, timeout):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""

def scan_devices(cfg):
    found = []
    timeout = cfg["hardware"].get("scan_timeout_sec", 4)
    try:
        from serial.tools import list_ports
        for p in list_ports.comports():
            found.append({"name": " ".join(str(x) for x in [p.device, p.description, p.manufacturer] if x), "where": p.device})
    except Exception:
        pass
    for pat in ("/dev/ttyUSB*", "/dev/ttyACM*", "/dev/cu.usb*"):
        for dev in glob.glob(pat):
            if not any(d["where"] == dev for d in found):
                found.append({"name": dev, "where": dev})
    system = platform.system()
    if system == "Linux" and shutil.which("lsusb"):
        for line in run_cmd(["lsusb"], timeout).splitlines():
            if line.strip():
                found.append({"name": line.strip(), "where": "usb"})
    elif system == "Darwin":
        out = run_cmd(["system_profiler", "SPUSBDataType"], timeout)
        for line in out.splitlines():
            if ":" in line and line.strip() and not line.strip().endswith(":"):
                found.append({"name": line.strip(), "where": "usb"})
    elif system == "Windows":
        ps = "Get-PnpDevice -PresentOnly | ForEach-Object { $_.FriendlyName }"
        out = run_cmd(["powershell", "-NoProfile", "-Command", ps], timeout)
        for line in out.splitlines():
            if line.strip():
                found.append({"name": line.strip(), "where": "pnp"})
    if system == "Linux":
        for name in ("bluetoothctl",):
            if shutil.which(name):
                found.append({"name": "bluetooth host adapter", "where": name})
        if glob.glob("/sys/class/net/wl*"):
            found.append({"name": "wireless wlan interface", "where": "/sys/class/net"})
    return found

def hardware_status(cfg, devices=None):
    if devices is None:
        devices = scan_devices(cfg)
    blob = "\n".join(d["name"].lower() for d in devices)
    rows = []
    for mod, info in cfg["hardware"]["modules"].items():
        hit = None
        for needle in info["match"]:
            if needle.lower() in blob:
                hit = needle
                break
        rows.append({"module": mod, "label": info["label"], "ready": bool(hit),
                     "needs": info["needs"], "part": info["part"], "price": info["price"],
                     "matched": hit})
    return rows

def print_doctor(cfg):
    devices = scan_devices(cfg)
    print("KillSiS Flipper - hardware doctor")
    print("Devices seen: " + str(len(devices)))
    for d in devices[:30]:
        print("  " + d["where"] + "  " + d["name"][:100])
    print()
    print("%-28s %-16s %s" % ("MODULE", "STATUS", "REQUIRED HARDWARE"))
    for row in hardware_status(cfg, devices):
        status = "READY" if row["ready"] else "NEEDS " + row["needs"]
        print("%-28s %-16s %s (~%s)" % (row["label"], status, row["part"], row["price"]))
    print()
    print("DEMO mode works with zero hardware: analyzers, file formats,")
    print("protocol decoders and simulated signals are all usable.")
    return 0

def parse_kv_file(path):
    data = {}
    raw = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.strip()
                if k in ("RAW_Data", "data") and v.replace("-", "").replace(" ", "").isdigit():
                    raw.extend(int(x) for x in v.split())
                    data[k] = v
                else:
                    data[k] = v
            else:
                raw.append(line)
    if raw:
        data["_raw_lines"] = raw
    return data

def write_kv_file(path, pairs):
    with open(path, "w", encoding="utf-8") as f:
        for k, v in pairs:
            f.write(str(k) + ": " + str(v) + "\n")

def demo_sub_pulses(cfg, code=0xA5C3F1, bits=24):
    rnd = random.Random(cfg.get("demo_seed", 1337))
    pulses = []
    for _ in range(3):
        for i in range(bits - 1, -1, -1):
            bit = (code >> i) & 1
            jitter = rnd.randint(-25, 25)
            if bit:
                pulses += [1050 + jitter, -350]
            else:
                pulses += [350 + jitter, -1050]
        pulses += [350, -10850]
    return pulses

def decode_ook(pulses):
    vals = [abs(int(p)) for p in pulses if int(p) != 0]
    if len(vals) < 8:
        return {"protocol": "unknown", "bits": "", "confidence": 0}
    pairs = []
    i = 0
    while i + 1 < len(pulses):
        hi = abs(int(pulses[i]))
        lo = abs(int(pulses[i + 1]))
        if lo > 6000:
            i += 2
            continue
        pairs.append((hi, lo))
        i += 2
    if not pairs:
        return {"protocol": "unknown", "bits": "", "confidence": 0}
    shorts = sorted(min(a, b) for a, b in pairs)
    base = shorts[len(shorts) // 2]
    bits = ""
    for hi, lo in pairs:
        bits += "1" if hi > lo else "0"
    frames = []
    cur = ""
    i = 0
    while i + 1 < len(pulses):
        hi = abs(int(pulses[i]))
        lo = abs(int(pulses[i + 1]))
        if lo > 6000:
            if cur:
                frames.append(cur)
                cur = ""
        else:
            cur += "1" if hi > lo else "0"
        i += 2
    if cur:
        frames.append(cur)
    frame = max(frames, key=len) if frames else bits
    proto = "unknown OOK/ASK"
    conf = 40
    if 200 <= base <= 600 and len(frame) in (12, 24, 25):
        proto = "Princeton / PT2262 fixed code"
        conf = 85
    elif 250 <= base <= 450 and len(frame) in (12, 24):
        proto = "CAME fixed code"
        conf = 70
    elif 600 <= base <= 900 and len(frame) in (12, 24):
        proto = "Nice FLO fixed code"
        conf = 65
    value = int(frame, 2) if frame and set(frame) <= {"0", "1"} else 0
    return {"protocol": proto, "bits": frame, "bit_count": len(frame),
            "value_hex": hex(value), "base_pulse_us": base,
            "frames_seen": len(frames), "confidence": conf}

def analyze_sub(path, cfg):
    data = parse_kv_file(path)
    pulses = data.get("_raw_lines", [])
    pulses = [p for p in pulses if isinstance(p, int)]
    out = {"file": path, "frequency_hz": data.get("Frequency"),
           "preset": data.get("Preset"), "protocol_field": data.get("Protocol"),
           "pulses": len(pulses)}
    if pulses:
        out.update(decode_ook(pulses))
        total = sum(abs(p) for p in pulses)
        out["duration_ms"] = round(total / 1000.0, 2)
    if data.get("Key"):
        out["key"] = data["Key"]
    return out

def make_sub(path, cfg, freq=None, code=0xA5C3F1):
    freq = freq or cfg["subghz"]["frequencies_hz"][1]
    pulses = demo_sub_pulses(cfg, code)
    lines = []
    for i in range(0, len(pulses), 16):
        lines.append(("RAW_Data", " ".join(str(p) for p in pulses[i:i + 16])))
    write_kv_file(path, [("Filetype", "Flipper SubGhz RAW File"), ("Version", "1"),
                         ("Frequency", freq), ("Preset", "FuriHalSubGhzPresetOok650Async"),
                         ("Protocol", "RAW")] + lines)
    return path

def ndef_build_text(text, lang="en"):
    payload = bytes([len(lang)]) + lang.encode() + text.encode()
    return bytes([0xD1, 0x01, len(payload)]) + b"T" + payload

def ndef_build_uri(uri):
    prefixes = [(0x04, "https://"), (0x03, "http://"), (0x02, "https://www."), (0x01, "http://www.")]
    code = 0x00
    rest = uri
    for c, p in sorted(prefixes, key=lambda x: -len(x[1])):
        if uri.startswith(p):
            code = c
            rest = uri[len(p):]
            break
    payload = bytes([code]) + rest.encode()
    return bytes([0xD1, 0x01, len(payload)]) + b"U" + payload

def ndef_parse(data):
    records = []
    i = 0
    uri_prefix = {0: "", 1: "http://www.", 2: "https://www.", 3: "http://", 4: "https://"}
    while i + 3 <= len(data):
        head = data[i]
        tnf = head & 0x07
        short = bool(head & 0x10)
        type_len = data[i + 1]
        if short:
            payload_len = data[i + 2]
            pos = i + 3
        else:
            if i + 6 > len(data):
                break
            payload_len = struct.unpack(">I", data[i + 2:i + 6])[0]
            pos = i + 6
        rtype = data[pos:pos + type_len]
        pos += type_len
        payload = data[pos:pos + payload_len]
        rec = {"tnf": tnf, "type": rtype.decode(errors="replace")}
        if rtype == b"T" and payload:
            lang_len = payload[0] & 0x3F
            rec["lang"] = payload[1:1 + lang_len].decode(errors="replace")
            rec["text"] = payload[1 + lang_len:].decode(errors="replace")
        elif rtype == b"U" and payload:
            rec["uri"] = uri_prefix.get(payload[0], "") + payload[1:].decode(errors="replace")
        else:
            rec["payload_hex"] = payload.hex().upper()
        records.append(rec)
        i = pos + payload_len
        if head & 0x40:
            break
    return records

def analyze_nfc(path, cfg):
    data = parse_kv_file(path)
    out = {"file": path, "device_type": data.get("Device type"),
           "uid": data.get("UID"), "atqa": data.get("ATQA"), "sak": data.get("SAK")}
    blocks = {}
    for k, v in data.items():
        m = re.match(r"Block (\d+)", k)
        if m:
            blocks[int(m.group(1))] = v.replace(" ", "").upper()
    if blocks:
        out["blocks"] = len(blocks)
        out["sectors"] = (max(blocks) // 4) + 1
        defaults = [k.upper() for k in cfg["nfc"]["default_keys"]]
        weak = []
        for idx, block in sorted(blocks.items()):
            if idx % 4 == 3 and len(block) >= 32:
                key_a = block[:12]
                key_b = block[20:32]
                if key_a in defaults or key_b in defaults:
                    weak.append({"sector": idx // 4, "key_a_default": key_a in defaults,
                                 "key_b_default": key_b in defaults})
        out["sectors_with_default_keys"] = weak
        out["note"] = "Default keys are public knowledge. Change them on cards you own."
    return out

def em4100_encode(customer, code):
    nibbles = []
    val = ((customer & 0xFF) << 32) | (code & 0xFFFFFFFF)
    for i in range(9, -1, -1):
        nibbles.append((val >> (i * 4)) & 0xF)
    bits = "1" * 9
    col = [0, 0, 0, 0]
    for n in nibbles:
        row = [(n >> 3) & 1, (n >> 2) & 1, (n >> 1) & 1, n & 1]
        parity = sum(row) % 2
        bits += "".join(str(b) for b in row) + str(parity)
        for j in range(4):
            col[j] ^= row[j]
    bits += "".join(str(c) for c in col) + "0"
    return bits

def em4100_decode(bits):
    bits = bits.strip()
    if len(bits) != 64 or set(bits) - {"0", "1"}:
        raise ValueError("EM4100 frame must be 64 bits of 0/1")
    if bits[:9] != "1" * 9:
        raise ValueError("EM4100 header missing (9 one bits)")
    nibbles = []
    pos = 9
    for _ in range(10):
        chunk = bits[pos:pos + 5]
        row = [int(c) for c in chunk[:4]]
        if sum(row) % 2 != int(chunk[4]):
            raise ValueError("EM4100 row parity error")
        nibbles.append(int(chunk[:4], 2))
        pos += 5
    val = 0
    for n in nibbles:
        val = (val << 4) | n
    return {"customer": (val >> 32) & 0xFF, "code": val & 0xFFFFFFFF,
            "hex": "%010X" % val, "stop_bit": bits[-1]}

def wiegand26_encode(facility, card):
    data = ((facility & 0xFF) << 16) | (card & 0xFFFF)
    bits = format(data, "024b")
    even = str(bits[:12].count("1") % 2)
    odd = str(1 - (bits[12:].count("1") % 2))
    return even + bits + odd

def wiegand26_decode(bits):
    bits = bits.strip()
    if len(bits) != 26 or set(bits) - {"0", "1"}:
        raise ValueError("Wiegand frame must be 26 bits")
    data = bits[1:25]
    if str(data[:12].count("1") % 2) != bits[0]:
        raise ValueError("Wiegand even parity error")
    if str(1 - (data[12:].count("1") % 2)) != bits[25]:
        raise ValueError("Wiegand odd parity error")
    return {"facility": int(data[:8], 2), "card": int(data[8:], 2)}

def nec_encode(address, command, samsung=False):
    if samsung:
        payload = [address & 0xFF, address & 0xFF, command & 0xFF, (~command) & 0xFF]
        timings = [4500, -4500]
    else:
        payload = [address & 0xFF, (~address) & 0xFF, command & 0xFF, (~command) & 0xFF]
        timings = [9000, -4500]
    for byte in payload:
        for i in range(8):
            timings.append(560)
            timings.append(-1690 if (byte >> i) & 1 else -560)
    timings.append(560)
    return timings

def nec_decode(timings):
    vals = [abs(int(t)) for t in timings]
    if len(vals) < 10:
        raise ValueError("IR timings too short")
    samsung = vals[0] < 6000
    pos = 2
    payload = []
    for _ in range(4):
        byte = 0
        for i in range(8):
            if pos + 1 >= len(vals):
                raise ValueError("IR frame truncated")
            if vals[pos + 1] > 1000:
                byte |= 1 << i
            pos += 2
        payload.append(byte)
    proto = "Samsung" if samsung else "NEC"
    ok = True
    if samsung:
        ok = payload[0] == payload[1] and payload[2] == ((~payload[3]) & 0xFF)
    else:
        ok = payload[0] == ((~payload[1]) & 0xFF) and payload[2] == ((~payload[3]) & 0xFF)
    return {"protocol": proto, "address": payload[0], "command": payload[2],
            "bytes": payload, "checksum_ok": ok}

def rc5_encode(address, command):
    frame = [1, 1, (command >> 6) & 1]
    for i in range(4, -1, -1):
        frame.append((address >> i) & 1)
    for i in range(5, -1, -1):
        frame.append((command >> i) & 1)
    timings = []
    half = 889
    level = 1
    for bit in frame:
        first = bit
        second = 1 - bit
        for lvl in (first, second):
            signed = half if lvl else -half
            if timings and ((timings[-1] > 0) == (signed > 0)):
                timings[-1] += signed
            else:
                timings.append(signed)
    return timings

def dallas_crc8(data):
    crc = 0
    for byte in data:
        for _ in range(8):
            mix = (crc ^ byte) & 1
            crc >>= 1
            if mix:
                crc ^= 0x8C
            byte >>= 1
    return crc

def ibutton_parse(hexstr):
    raw = bytes.fromhex(hexstr.replace(" ", "").replace(":", ""))
    if len(raw) != 8:
        raise ValueError("iButton ROM is 8 bytes")
    return {"family": "%02X" % raw[0], "serial": raw[1:7].hex().upper(),
            "crc": "%02X" % raw[7], "crc_ok": dallas_crc8(raw[:7]) == raw[7]}

def ducky_validate(text, cfg):
    allowed = set(cfg["badusb"]["allowed_commands"])
    problems = []
    actions = []
    for num, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        word = stripped.split(None, 1)[0].upper()
        if word not in allowed:
            problems.append({"line": num, "command": word, "error": "unknown command"})
        else:
            actions.append({"line": num, "command": word,
                            "arg": stripped[len(word):].strip()})
    return {"ok": not problems, "problems": problems, "actions": actions}

def ducky_run(text, cfg, dry_run=True, confirmed=False):
    report = ducky_validate(text, cfg)
    if not report["ok"]:
        return {"ran": False, "reason": "validation failed", "report": report}
    if dry_run:
        return {"ran": False, "dry_run": True, "actions": report["actions"]}
    if not confirmed:
        return {"ran": False, "reason": "refused: pass --confirm to type on this machine"}
    try:
        import pyautogui
    except Exception:
        return {"ran": False, "reason": "NEEDS ADAPTER: pyautogui not installed, or use an RP2040/Pro Micro HID board"}
    delay = cfg["badusb"].get("type_delay_ms", 12) / 1000.0
    for act in report["actions"]:
        cmd = act["command"]
        arg = act["arg"]
        if cmd == "REM":
            continue
        elif cmd in ("STRING", "STRINGLN"):
            pyautogui.typewrite(arg, interval=delay)
            if cmd == "STRINGLN":
                pyautogui.press("enter")
        elif cmd == "DELAY":
            time.sleep(min(int(arg or 0), 60000) / 1000.0)
        elif cmd in ("GUI", "WINDOWS"):
            keys = ["win"] + arg.lower().split()
            pyautogui.hotkey(*keys)
        elif cmd in ("CTRL", "CONTROL", "ALT", "SHIFT"):
            base = {"CONTROL": "ctrl"}.get(cmd, cmd.lower())
            pyautogui.hotkey(base, *arg.lower().split())
        else:
            pyautogui.press(cmd.lower())
    return {"ran": True, "actions": len(report["actions"])}

def ble_parse(hexstr):
    data = bytes.fromhex(hexstr.replace(" ", ""))
    out = []
    i = 0
    names = {0x01: "flags", 0x03: "uuid16_complete", 0x09: "name", 0x0A: "tx_power", 0xFF: "manufacturer"}
    while i < len(data):
        length = data[i]
        if length == 0 or i + 1 + length > len(data):
            break
        kind = data[i + 1]
        payload = data[i + 2:i + 1 + length]
        item = {"type": hex(kind), "name": names.get(kind, "unknown"), "hex": payload.hex().upper()}
        if kind == 0x09:
            item["value"] = payload.decode(errors="replace")
        if kind == 0xFF and len(payload) >= 2:
            item["company_id"] = "0x%04X" % struct.unpack("<H", payload[:2])[0]
        out.append(item)
        i += 1 + length
    return out

def wifi_scan(cfg):
    system = platform.system()
    timeout = cfg["hardware"].get("scan_timeout_sec", 4)
    out = ""
    if system == "Linux" and shutil.which("nmcli"):
        out = run_cmd(["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list"], timeout)
    elif system == "Windows":
        out = run_cmd(["netsh", "wlan", "show", "networks", "mode=bssid"], timeout)
    elif system == "Darwin":
        airport = "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport"
        if os.path.exists(airport):
            out = run_cmd([airport, "-s"], timeout)
    if not out.strip():
        return {"networks": [], "note": "NEEDS ANTENNA/ADAPTER: no WiFi scan tool or interface available here. Demo data follows.",
                "demo": [{"ssid": "KillSiS-Lab", "signal": 82, "security": "WPA2"},
                         {"ssid": "HomeNet", "signal": 64, "security": "WPA3"}]}
    return {"raw": out.strip().splitlines()[:60]}

def totp(secret, cfg, when=None):
    when = int(time.time()) if when is None else int(when)
    period = cfg["totp"].get("period", 30)
    digits = cfg["totp"].get("digits", 6)
    algo = cfg["totp"].get("algorithm", "sha1")
    key = base64.b32decode(secret.replace(" ", "").upper() + "=" * ((8 - len(secret.replace(" ", "")) % 8) % 8))
    counter = struct.pack(">Q", when // period)
    digest = hmac.new(key, counter, getattr(hashlib, algo)).digest()
    off = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[off:off + 4])[0] & 0x7FFFFFFF
    return str(code % (10 ** digits)).zfill(digits)

def gen_password(cfg, length=None):
    length = length or cfg["password"].get("length", 20)
    alphabet = string.ascii_letters + string.digits + cfg["password"].get("symbols", "")
    return "".join(secrets.choice(alphabet) for _ in range(length))

def demo_signal(mod, cfg):
    rnd = random.Random(cfg.get("demo_seed", 1337) + len(mod))
    if mod == "subghz":
        pulses = demo_sub_pulses(cfg)
        return {"module": mod, "simulated": True, "pulses": len(pulses),
                "decoded": decode_ook(pulses)}
    if mod == "spectrum":
        freqs = cfg["subghz"]["frequencies_hz"]
        return {"module": mod, "simulated": True,
                "peaks": [{"hz": f + rnd.randint(-40000, 40000), "dbm": rnd.randint(-95, -45)} for f in freqs]}
    if mod == "nfc":
        uid = " ".join("%02X" % rnd.randint(0, 255) for _ in range(4))
        return {"module": mod, "simulated": True, "uid": uid,
                "ndef": ndef_parse(ndef_build_text("KillSiS demo tag"))}
    if mod == "rfid":
        bits = em4100_encode(0x12, 0x345678)
        return {"module": mod, "simulated": True, "em4100": em4100_decode(bits)}
    if mod == "infrared":
        t = nec_encode(0x20, 0x10)
        return {"module": mod, "simulated": True, "decoded": nec_decode(t)}
    if mod == "bluetooth":
        adv = bytes([2, 1, 6, 9, 9]) + b"KillSiS!"
        return {"module": mod, "simulated": True, "advertisement": ble_parse(adv.hex())}
    return {"module": mod, "simulated": True, "note": "Demo data. Connect the hardware listed by doctor for live use."}

def library_list(cfg):
    root = cfg.get("library_dir", "captures")
    rows = []
    if os.path.isdir(root):
        for name in sorted(os.listdir(root)):
            path = os.path.join(root, name)
            if os.path.isfile(path):
                rows.append({"name": name, "bytes": os.path.getsize(path),
                             "kind": os.path.splitext(name)[1].lstrip(".") or "file"})
    return rows

class BridgeError(Exception):
    pass

def bridge_cfg(cfg):
    return cfg.get("bridge", {})

def chunked(items, size):
    size = max(1, int(size))
    return [items[i:i + size] for i in range(0, len(items), size)]

def tx_band_check(freq, cfg):
    bcfg = bridge_cfg(cfg)
    freq = int(freq)
    for lo, hi in bcfg.get("allowed_tx_bands_hz", []):
        if int(lo) <= freq <= int(hi):
            return True, "inside allowed TX band"
    bands = ", ".join("%.3f-%.3f MHz" % (lo / 1e6, hi / 1e6) for lo, hi in bcfg.get("allowed_tx_bands_hz", []))
    return False, "%.3f MHz is outside allowed TX bands (%s)" % (freq / 1e6, bands)

def confirm_tx(cfg, assume_yes=False, ask=None):
    bcfg = bridge_cfg(cfg)
    if assume_yes or not bcfg.get("confirm_before_tx", True):
        return True
    marker = bcfg.get("tx_confirm_file", ".killsis_tx_confirmed")
    if bcfg.get("remember_tx_confirm", True) and marker and os.path.exists(marker):
        return True
    print(cfg["subghz"].get("legal_note", ""))
    print("Transmit only to devices you own, on bands legal in your country.")
    ask = ask or input
    try:
        answer = ask("Type yes to transmit: ").strip().lower()
    except EOFError:
        return False
    if answer != "yes":
        return False
    if bcfg.get("remember_tx_confirm", True) and marker:
        try:
            with open(marker, "w", encoding="utf-8") as f:
                f.write("confirmed\n")
        except OSError:
            pass
    return True

class Bridge:
    def __init__(self, ser, cfg, port=""):
        self.ser = ser
        self.cfg = cfg
        self.port = port

    def send_line(self, line):
        self.ser.write((line.strip() + "\n").encode())

    def read_line(self):
        raw = self.ser.readline()
        if not raw:
            return ""
        if isinstance(raw, bytes):
            raw = raw.decode(errors="replace")
        return raw.strip()

    def command(self, line):
        self.send_line(line)
        while True:
            resp = self.read_line()
            if not resp:
                raise BridgeError("bridge timeout waiting for reply to " + line.split()[0])
            if resp.startswith("OK"):
                return resp
            if resp.startswith("ERR"):
                raise BridgeError("bridge error: " + resp[3:].strip())
            if resp.startswith("RX_") or resp.startswith("IR_"):
                continue

    def ping(self):
        return "KILLSIS-BRIDGE" in self.command("PING")

    def set_freq(self, freq):
        return self.command("FREQ %d" % int(freq))

    def rssi(self):
        resp = self.command("RSSI")
        parts = resp.split()
        return int(parts[-1]) if parts and parts[-1].lstrip("-").isdigit() else None

    def capture(self, freq, timeout_sec=None):
        bcfg = bridge_cfg(self.cfg)
        timeout_sec = timeout_sec or bcfg.get("capture_timeout_sec", 30)
        self.command("RX_START %d" % int(freq))
        deadline = time.time() + timeout_sec
        timings = []
        total = None
        try:
            while time.time() < deadline:
                line = self.read_line()
                if not line:
                    continue
                if line.startswith("RX_BEGIN"):
                    parts = line.split()
                    total = int(parts[2]) if len(parts) > 2 else None
                    timings = []
                elif line.startswith("RX_DATA"):
                    timings.extend(int(x) for x in line.split()[1:])
                elif line.startswith("RX_END"):
                    if total is not None and len(timings) != total:
                        raise BridgeError("captured frame truncated: %d of %d timings" % (len(timings), total))
                    return {"frequency_hz": int(freq), "timings": timings,
                            "decoded": decode_ook(timings)}
                elif line.startswith("ERR"):
                    raise BridgeError("bridge error: " + line[3:].strip())
        finally:
            try:
                self.command("RX_STOP")
            except BridgeError:
                pass
        raise BridgeError("no signal captured in %s seconds" % timeout_sec)

    def send_raw(self, freq, timings, repeat=None, gap_ms=None):
        bcfg = bridge_cfg(self.cfg)
        repeat = int(repeat or bcfg.get("repeat", 3))
        gap_ms = int(gap_ms if gap_ms is not None else bcfg.get("gap_ms", 120))
        timings = [int(t) for t in timings]
        self.command("TX_RAW %d %d %d %d" % (int(freq), repeat, gap_ms, len(timings)))
        for part in chunked(timings, bcfg.get("chunk_timings", 64)):
            self.send_line("TX_DATA " + " ".join(str(t) for t in part))
        return self.command("TX_GO")

    def send_key(self, freq, protocol, key_hex, bits, te, repeat=None, gap_ms=None):
        bcfg = bridge_cfg(self.cfg)
        repeat = int(repeat or bcfg.get("repeat", 3))
        gap_ms = int(gap_ms if gap_ms is not None else bcfg.get("gap_ms", 120))
        proto = str(protocol).strip().lower().replace(" ", "_")
        return self.command("TX_KEY %d %s %s %d %d %d %d" %
                            (int(freq), proto, str(key_hex).replace(" ", ""), int(bits), int(te), repeat, gap_ms))

    def ir_send(self, protocol, address, command, repeat=1):
        return self.command("IR_TX %s %d %d %d" % (str(protocol).lower(), int(address), int(command), int(repeat)))

    def ir_send_raw(self, timings, carrier_hz=38000, repeat=1):
        bcfg = bridge_cfg(self.cfg)
        timings = [int(t) for t in timings]
        self.command("IR_RAW %d %d %d" % (int(carrier_hz), int(repeat), len(timings)))
        for part in chunked(timings, bcfg.get("chunk_timings", 64)):
            self.send_line("IR_DATA " + " ".join(str(t) for t in part))
        return self.command("IR_GO")

def open_serial(port, cfg):
    try:
        import serial
    except Exception:
        raise BridgeError("pyserial is not installed. Run: pip install pyserial")
    bcfg = bridge_cfg(cfg)
    return serial.Serial(port, int(bcfg.get("baud", 115200)),
                         timeout=float(bcfg.get("timeout_sec", 3)))

def bridge_candidates(cfg, devices=None):
    bcfg = bridge_cfg(cfg)
    wanted = bcfg.get("port", "auto")
    if wanted and wanted != "auto":
        return [wanted]
    if devices is None:
        devices = scan_devices(cfg)
    needles = [n.lower() for n in bcfg.get("match", [])]
    ports = []
    for dev in devices:
        where = dev.get("where", "")
        if not (where.startswith("/dev/") or re.match(r"COM\d+$", where)):
            continue
        name = dev.get("name", "").lower()
        if not needles or any(n in name for n in needles):
            ports.append(where)
    return ports

def find_bridge(cfg, devices=None, opener=None, port=None):
    opener = opener or open_serial
    candidates = [port] if port else bridge_candidates(cfg, devices)
    errors = []
    for cand in candidates:
        try:
            ser = opener(cand, cfg)
            bridge = Bridge(ser, cfg, cand)
            time.sleep(0.2)
            if bridge.ping():
                return bridge
            errors.append(cand + ": no bridge reply")
        except Exception as e:
            errors.append(cand + ": " + str(e))
    return None

def no_bridge_text(cfg):
    info = cfg["hardware"]["modules"]["subghz"]
    return ("=" * 64 + "\nNEEDS ANTENNA: Sub-GHz capture / clone / retransmit" +
            "\nRequired: " + info["part"] + "  (~" + info["price"] + ")" +
            "\nWire the CC1101 to an ESP32/Arduino, flash firmware/esp32_cc1101.ino" +
            "\n(or arduino_cc1101.ino), plug it in over USB, then retry." +
            "\nWiring table is in README.md. Analyzers and demo still work.\n" + "=" * 64)

def require_bridge(cfg, port=None):
    bridge = find_bridge(cfg, port=port)
    if bridge is None:
        print(no_bridge_text(cfg))
        raise BridgeError("no CC1101 bridge found on serial ports")
    print("[READY] bridge on " + str(bridge.port))
    return bridge

def save_capture_sub(path, freq, timings):
    lines = []
    for part in chunked([int(t) for t in timings], 16):
        lines.append(("RAW_Data", " ".join(str(t) for t in part)))
    write_kv_file(path, [("Filetype", "Flipper SubGhz RAW File"), ("Version", "1"),
                         ("Frequency", int(freq)),
                         ("Preset", "FuriHalSubGhzPresetOok650Async"),
                         ("Protocol", "RAW")] + lines)
    return path

def load_sub_signal(path):
    data = parse_kv_file(path)
    freq = int(data.get("Frequency") or 433920000)
    pulses = [p for p in data.get("_raw_lines", []) if isinstance(p, int)]
    if pulses:
        return {"frequency_hz": freq, "timings": pulses, "protocol": "RAW"}
    if data.get("Key"):
        return {"frequency_hz": freq, "protocol": data.get("Protocol", "Princeton"),
                "key": data["Key"].replace(" ", ""), "bits": int(data.get("Bit") or 24),
                "te": int(data.get("TE") or 350)}
    raise ValueError("no RAW_Data or Key found in " + path)

def guard_tx(freq, cfg, assume_yes=False):
    ok, msg = tx_band_check(freq, cfg)
    if not ok:
        mode = bridge_cfg(cfg).get("tx_band_mode", "block")
        print("WARNING: " + msg)
        if mode == "block":
            raise BridgeError("TX blocked: " + msg + ". Edit bridge.allowed_tx_bands_hz in config if this band is legal for you.")
    if not confirm_tx(cfg, assume_yes):
        raise BridgeError("TX cancelled by user")

def sub_capture(cfg, freq=None, out=None, port=None, timeout_sec=None, bridge=None):
    freq = int(freq or cfg["subghz"]["frequencies_hz"][1])
    bridge = bridge or require_bridge(cfg, port)
    print("Listening on %.3f MHz, press the remote button..." % (freq / 1e6))
    cap = bridge.capture(freq, timeout_sec)
    out = out or os.path.join(cfg.get("library_dir", "captures"),
                              "clone_%d.sub" % int(time.time()))
    folder = os.path.dirname(out)
    if folder:
        os.makedirs(folder, exist_ok=True)
    save_capture_sub(out, cap["frequency_hz"], cap["timings"])
    cap["saved"] = out
    cap["pulses"] = len(cap["timings"])
    return cap

def sub_send(cfg, path, repeat=None, gap_ms=None, port=None, assume_yes=False, bridge=None):
    sig = load_sub_signal(path)
    guard_tx(sig["frequency_hz"], cfg, assume_yes)
    bridge = bridge or require_bridge(cfg, port)
    if sig["protocol"] == "RAW":
        resp = bridge.send_raw(sig["frequency_hz"], sig["timings"], repeat, gap_ms)
        sent = {"file": path, "frequency_hz": sig["frequency_hz"],
                "pulses": len(sig["timings"]), "reply": resp}
    else:
        resp = bridge.send_key(sig["frequency_hz"], sig["protocol"], sig["key"],
                               sig["bits"], sig["te"], repeat, gap_ms)
        sent = {"file": path, "frequency_hz": sig["frequency_hz"],
                "protocol": sig["protocol"], "key": sig["key"], "reply": resp}
    sent["repeat"] = int(repeat or bridge_cfg(cfg).get("repeat", 3))
    return sent

def load_ir_signal(path):
    data = parse_kv_file(path)
    raw = [p for p in data.get("_raw_lines", []) if isinstance(p, int)]
    if raw:
        return {"timings": raw, "carrier_hz": int(data.get("frequency") or 38000)}
    proto = (data.get("protocol") or "NEC").strip()
    def first_byte(value):
        parts = str(value or "0").split()
        return int(parts[0], 16) if parts else 0
    return {"protocol": proto, "address": first_byte(data.get("address")),
            "command": first_byte(data.get("command"))}

def ir_send(cfg, path, repeat=1, port=None, bridge=None):
    sig = load_ir_signal(path)
    bridge = bridge or require_bridge(cfg, port)
    if "timings" in sig:
        resp = bridge.ir_send_raw(sig["timings"], sig["carrier_hz"], repeat)
    else:
        resp = bridge.ir_send(sig["protocol"], sig["address"], sig["command"], repeat)
    return {"file": path, "signal": sig, "reply": resp}


def menu(cfg):
    mods = list(cfg["hardware"]["modules"].keys())
    status = {r["module"]: r for r in hardware_status(cfg)}
    while True:
        print()
        print("KillSiS Flipper")
        for i, mod in enumerate(mods, 1):
            row = status[mod]
            tag = "READY" if row["ready"] else "NEEDS " + row["needs"]
            print("%2d. %-28s [%s]" % (i, row["label"], tag))
        print(" d. hardware doctor")
        print(" q. quit")
        try:
            choice = input("> ").strip().lower()
        except EOFError:
            return 0
        if choice == "q":
            return 0
        if choice == "d":
            print_doctor(cfg)
            continue
        if choice.isdigit() and 1 <= int(choice) <= len(mods):
            mod = mods[int(choice) - 1]
            print(banner(mod, cfg, status[mod]["ready"]))
            print(json.dumps(demo_signal(mod, cfg), indent=2))
        else:
            print("Unknown choice.")

def show(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))
    return 0

def need_banner(mod, cfg):
    rows = {r["module"]: r for r in hardware_status(cfg)}
    if mod in rows and not rows[mod]["ready"]:
        print(banner(mod, cfg, False))
    return rows

def main(argv=None):
    ap = argparse.ArgumentParser(prog="killsis-flipper", description="Flipper Zero style multi-tool for PC. Hardware modules say clearly when an antenna/adapter is required.")
    ap.add_argument("--config", default=None)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("doctor")
    sub.add_parser("hardware")
    sub.add_parser("menu")
    p = sub.add_parser("demo"); p.add_argument("module")
    p = sub.add_parser("sub"); p.add_argument("action", choices=["analyze", "make", "demo", "capture", "send", "clone"]); p.add_argument("path", nargs="?"); p.add_argument("--freq", type=int); p.add_argument("--code", default="0xA5C3F1"); p.add_argument("--out"); p.add_argument("--port"); p.add_argument("--timeout", type=float); p.add_argument("--repeat", type=int); p.add_argument("--gap", type=int); p.add_argument("--yes", action="store_true"); p.add_argument("--send", action="store_true")
    p = sub.add_parser("nfc"); p.add_argument("action", choices=["analyze", "ndef-text", "ndef-uri", "demo"]); p.add_argument("value", nargs="?")
    p = sub.add_parser("rfid"); p.add_argument("action", choices=["em4100-encode", "em4100-decode", "wiegand-encode", "wiegand-decode", "demo"]); p.add_argument("a", nargs="?"); p.add_argument("b", nargs="?")
    p = sub.add_parser("ir"); p.add_argument("action", choices=["nec-encode", "nec-decode", "samsung-encode", "rc5-encode", "analyze", "demo", "send"]); p.add_argument("a", nargs="?"); p.add_argument("b", nargs="?"); p.add_argument("--port"); p.add_argument("--repeat", type=int, default=1)
    p = sub.add_parser("ibutton"); p.add_argument("hex")
    sub.add_parser("gpio")
    p = sub.add_parser("badusb"); p.add_argument("action", choices=["validate", "run"]); p.add_argument("path"); p.add_argument("--confirm", action="store_true")
    p = sub.add_parser("ble"); p.add_argument("action", choices=["parse", "demo"]); p.add_argument("hex", nargs="?")
    sub.add_parser("wifi")
    p = sub.add_parser("totp"); p.add_argument("secret")
    p = sub.add_parser("genpass"); p.add_argument("--length", type=int)
    p = sub.add_parser("hash"); p.add_argument("text")
    sub.add_parser("library")
    args = ap.parse_args(argv)
    cfg = load_cfg(args.config)
    cmd = args.cmd or "menu"
    try:
        if cmd in ("doctor", "hardware"):
            return print_doctor(cfg)
        if cmd == "menu":
            return menu(cfg)
        if cmd == "demo":
            need_banner(args.module, cfg)
            return show(demo_signal(args.module, cfg))
        if cmd == "sub":
            if args.action in ("capture", "send", "clone"):
                if args.action == "capture":
                    cap = sub_capture(cfg, args.freq, args.out or args.path, args.port, args.timeout)
                    cap.pop("timings", None)
                    return show(cap)
                if args.action == "send":
                    return show(sub_send(cfg, args.path, args.repeat, args.gap, args.port, args.yes))
                cap = sub_capture(cfg, args.freq, args.out or args.path, args.port, args.timeout)
                result = {"cloned": cap["saved"], "frequency_hz": cap["frequency_hz"],
                          "pulses": cap["pulses"], "decoded": cap["decoded"]}
                if args.send:
                    result["replay"] = sub_send(cfg, cap["saved"], args.repeat, args.gap, args.port, args.yes)
                return show(result)
            need_banner("subghz", cfg)
            print(cfg["subghz"].get("legal_note", ""))
            if args.action == "analyze":
                return show(analyze_sub(args.path, cfg))
            if args.action == "make":
                make_sub(args.path, cfg, args.freq, int(args.code, 0))
                print("Wrote " + args.path)
                return 0
            return show(demo_signal("subghz", cfg))
        if cmd == "nfc":
            need_banner("nfc", cfg)
            if args.action == "analyze":
                return show(analyze_nfc(args.value, cfg))
            if args.action == "ndef-text":
                data = ndef_build_text(args.value or "")
                return show({"ndef_hex": data.hex().upper(), "parsed": ndef_parse(data)})
            if args.action == "ndef-uri":
                data = ndef_build_uri(args.value or "")
                return show({"ndef_hex": data.hex().upper(), "parsed": ndef_parse(data)})
            return show(demo_signal("nfc", cfg))
        if cmd == "rfid":
            need_banner("rfid", cfg)
            if args.action == "em4100-encode":
                bits = em4100_encode(int(args.a, 0), int(args.b, 0))
                return show({"bits": bits, "decoded": em4100_decode(bits)})
            if args.action == "em4100-decode":
                return show(em4100_decode(args.a))
            if args.action == "wiegand-encode":
                bits = wiegand26_encode(int(args.a), int(args.b))
                return show({"bits": bits, "decoded": wiegand26_decode(bits)})
            if args.action == "wiegand-decode":
                return show(wiegand26_decode(args.a))
            return show(demo_signal("rfid", cfg))
        if cmd == "ir":
            need_banner("infrared", cfg)
            if args.action == "send":
                return show(ir_send(cfg, args.a, args.repeat, args.port))
            if args.action in ("nec-encode", "samsung-encode"):
                t = nec_encode(int(args.a, 0), int(args.b, 0), args.action.startswith("samsung"))
                return show({"timings_us": t, "decoded": nec_decode(t)})
            if args.action == "rc5-encode":
                return show({"timings_us": rc5_encode(int(args.a, 0), int(args.b, 0))})
            if args.action == "nec-decode":
                return show(nec_decode([int(x) for x in args.a.split(",")]))
            if args.action == "analyze":
                data = parse_kv_file(args.a)
                raw = [x for x in data.get("_raw_lines", []) if isinstance(x, int)]
                return show({"file": args.a, "protocol_field": data.get("Protocol"),
                             "address": data.get("Address"), "command": data.get("Command"),
                             "raw_pulses": len(raw)})
            return show(demo_signal("infrared", cfg))
        if cmd == "ibutton":
            need_banner("ibutton", cfg)
            return show(ibutton_parse(args.hex))
        if cmd == "gpio":
            need_banner("gpio", cfg)
            return show({"pins": ["3V3", "5V", "GND", "TX", "RX", "SDA", "SCL", "MOSI", "MISO", "SCK", "CS"],
                         "note": "Bridge UART/I2C/SPI through the USB adapter listed above. Logic capture files can be analyzed offline."})
        if cmd == "badusb":
            need_banner("badusb", cfg)
            with open(args.path, encoding="utf-8") as f:
                text = f.read()
            if args.action == "validate":
                return show(ducky_validate(text, cfg))
            return show(ducky_run(text, cfg, dry_run=not args.confirm, confirmed=args.confirm))
        if cmd == "ble":
            need_banner("bluetooth", cfg)
            if args.action == "parse":
                return show(ble_parse(args.hex))
            return show(demo_signal("bluetooth", cfg))
        if cmd == "wifi":
            need_banner("wifi", cfg)
            return show(wifi_scan(cfg))
        if cmd == "totp":
            print(totp(args.secret, cfg))
            return 0
        if cmd == "genpass":
            print(gen_password(cfg, args.length))
            return 0
        if cmd == "hash":
            raw = args.text.encode()
            return show({"md5": hashlib.md5(raw).hexdigest(),
                         "sha1": hashlib.sha1(raw).hexdigest(),
                         "sha256": hashlib.sha256(raw).hexdigest()})
        if cmd == "library":
            return show(library_list(cfg))
    except (ValueError, FileNotFoundError, KeyError, BridgeError) as e:
        print("Error: " + str(e), file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
