#!/usr/bin/env python3
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import flipper

CFG = flipper.load_cfg("/nonexistent-config.json")
passed = 0

def check(name, cond):
    global passed
    assert cond, name
    passed += 1
    print("ok - " + name)

with tempfile.TemporaryDirectory() as td:
    sub_path = os.path.join(td, "gate.sub")
    flipper.make_sub(sub_path, CFG, code=0x123456)
    info = flipper.analyze_sub(sub_path, CFG)
    check("sub roundtrip protocol", "PT2262" in info["protocol"])
    check("sub roundtrip value", info["value_hex"] == "0x123456")
    check("sub frequency", info["frequency_hz"] == "433920000")

    nfc_path = os.path.join(td, "card.nfc")
    with open(nfc_path, "w") as f:
        f.write("Device type: Mifare Classic\nUID: DE AD BE EF\n")
        for i in range(4):
            block = "FFFFFFFFFFFFFF078069FFFFFFFFFFFF" if i == 3 else "00" * 16
            f.write("Block %d: %s\n" % (i, block))
    nfc = flipper.analyze_nfc(nfc_path, CFG)
    check("nfc uid", nfc["uid"] == "DE AD BE EF")
    check("nfc default key flagged", len(nfc["sectors_with_default_keys"]) == 1)

    ir_path = os.path.join(td, "remote.ir")
    flipper.write_kv_file(ir_path, [("Filetype", "IR signals file"), ("name", "Power"),
                                    ("protocol", "NEC"), ("address", "20 00 00 00"),
                                    ("command", "10 00 00 00")])
    parsed = flipper.parse_kv_file(ir_path)
    check("ir file roundtrip", parsed["protocol"] == "NEC" and parsed["name"] == "Power")

bits = flipper.em4100_encode(0x12, 0x345678)
dec = flipper.em4100_decode(bits)
check("em4100 roundtrip", dec["customer"] == 0x12 and dec["code"] == 0x345678)
try:
    flipper.em4100_decode("1" * 64)
    check("em4100 parity rejects", False)
except ValueError:
    check("em4100 parity rejects", True)

w = flipper.wiegand26_encode(42, 12345)
wd = flipper.wiegand26_decode(w)
check("wiegand roundtrip", wd == {"facility": 42, "card": 12345})

t = flipper.nec_encode(0x20, 0x10)
nd = flipper.nec_decode(t)
check("nec roundtrip", nd["address"] == 0x20 and nd["command"] == 0x10 and nd["checksum_ok"])
s = flipper.nec_decode(flipper.nec_encode(0x07, 0x02, samsung=True))
check("samsung roundtrip", s["protocol"] == "Samsung" and s["checksum_ok"])
check("rc5 timings", len(flipper.rc5_encode(5, 12)) > 10)

raw = bytes([0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD])
rom = raw + bytes([flipper.dallas_crc8(raw)])
ib = flipper.ibutton_parse(rom.hex())
check("ibutton crc", ib["crc_ok"] and ib["family"] == "01")

recs = flipper.ndef_parse(flipper.ndef_build_text("salut"))
check("ndef text", recs[0]["text"] == "salut")
recs = flipper.ndef_parse(flipper.ndef_build_uri("https://example.com/x"))
check("ndef uri", recs[0]["uri"] == "https://example.com/x")

good = flipper.ducky_validate("REM hi\nGUI r\nSTRING notepad\nENTER\n", CFG)
check("ducky valid", good["ok"] and len(good["actions"]) == 4)
bad = flipper.ducky_validate("EVILCMD now\n", CFG)
check("ducky rejects unknown", not bad["ok"])
dry = flipper.ducky_run("STRING hello\n", CFG, dry_run=True)
check("ducky dry-run default", dry["dry_run"] and not dry["ran"])
refused = flipper.ducky_run("STRING hello\n", CFG, dry_run=False, confirmed=False)
check("ducky needs confirm", not refused["ran"])

rows = flipper.hardware_status(CFG, devices=[])
check("doctor needs antenna", all(not r["ready"] for r in rows))
check("doctor names cc1101", "CC1101" in rows[0]["part"] and rows[0]["needs"] == "ANTENNA")
rows2 = flipper.hardware_status(CFG, devices=[{"name": "CP2102 USB to UART", "where": "COM3"}])
gpio = [r for r in rows2 if r["module"] == "gpio"][0]
check("doctor detects uart adapter", gpio["ready"])

demo = flipper.demo_signal("subghz", CFG)
check("demo subghz decodes", demo["decoded"]["value_hex"] == "0xa5c3f1")
check("demo nfc", flipper.demo_signal("nfc", CFG)["simulated"])
adv = flipper.ble_parse(bytes([2, 1, 6, 9, 9]).hex() + b"KillSiS!".hex())
check("ble parse name", any(a.get("value") == "KillSiS!" for a in adv))

check("totp shape", len(flipper.totp("JBSWY3DPEHPK3PXP", CFG, when=1700000000)) == 6)
check("genpass length", len(flipper.gen_password(CFG, 24)) == 24)
banner = flipper.banner("subghz", CFG, ready=False)
check("banner screams needs antenna", "NEEDS ANTENNA" in banner and "DEMO" in banner)

class FakeSerial:
    def __init__(self, pulses):
        self.pulses = pulses
        self.inbox = []
        self.sent = []
        self.tx_data = []
    def write(self, raw):
        line = raw.decode().strip()
        self.sent.append(line)
        parts = line.split()
        if not parts:
            return len(raw)
        cmd = parts[0]
        if cmd == "PING":
            self.inbox.append("OK KILLSIS-BRIDGE 1")
        elif cmd == "RX_START":
            freq = parts[1]
            self.inbox.append("OK RX")
            self.inbox.append("RX_BEGIN " + freq + " " + str(len(self.pulses)))
            for i in range(0, len(self.pulses), 64):
                self.inbox.append("RX_DATA " + " ".join(str(t) for t in self.pulses[i:i + 64]))
            self.inbox.append("RX_END")
        elif cmd == "RX_STOP":
            self.inbox.append("OK STOP")
        elif cmd in ("TX_RAW", "IR_RAW"):
            self.tx_data = []
            self.inbox.append("OK READY")
        elif cmd in ("TX_DATA", "IR_DATA"):
            self.tx_data.extend(int(x) for x in parts[1:])
        elif cmd in ("TX_GO", "IR_GO", "TX_KEY", "IR_TX"):
            self.inbox.append("OK SENT")
        elif cmd == "FREQ":
            self.inbox.append("OK FREQ " + parts[1])
        elif cmd == "RSSI":
            self.inbox.append("OK RSSI -67")
        else:
            self.inbox.append("ERR unknown command")
        return len(raw)
    def readline(self):
        if self.inbox:
            return (self.inbox.pop(0) + "\n").encode()
        return b""

fake = FakeSerial(flipper.demo_sub_pulses(CFG, code=0x123456))
bridge = flipper.Bridge(fake, CFG, "FAKE0")
check("bridge ping", bridge.ping())
check("bridge rssi", bridge.rssi() == -67)

with tempfile.TemporaryDirectory() as td:
    out = os.path.join(td, "clone.sub")
    cap = flipper.sub_capture(CFG, 433920000, out, bridge=bridge)
    check("capture saves clone file", os.path.exists(out) and cap["pulses"] > 100)
    check("capture decodes protocol", cap["decoded"]["value_hex"] == "0x123456")
    info = flipper.analyze_sub(out, CFG)
    check("clone roundtrip value", info["value_hex"] == "0x123456")
    sent = flipper.sub_send(CFG, out, repeat=2, assume_yes=True, bridge=bridge)
    check("send replay ok", sent["reply"] == "OK SENT" and sent["repeat"] == 2)
    check("send transmits exact timings", fake.tx_data == cap["timings"])
    tx_lines = [l for l in fake.sent if l.startswith("TX_RAW")]
    check("tx_raw header", tx_lines and tx_lines[-1].split()[1] == "433920000")
    check("tx chunked", all(len(l.split()) <= 65 for l in fake.sent if l.startswith("TX_DATA")))

    key_path = os.path.join(td, "key.sub")
    flipper.write_kv_file(key_path, [("Filetype", "Flipper SubGhz Key File"), ("Frequency", 433920000),
                                     ("Protocol", "Princeton"), ("Bit", 24),
                                     ("Key", "00 00 00 00 12 34 56"), ("TE", 350)])
    flipper.sub_send(CFG, key_path, assume_yes=True, bridge=bridge)
    check("tx_key sent", any(l.startswith("TX_KEY 433920000 princeton 00000000123456 24 350") for l in fake.sent))

    ir_path2 = os.path.join(td, "tv.ir")
    flipper.write_kv_file(ir_path2, [("Filetype", "IR signals file"), ("name", "Power"),
                                     ("protocol", "NEC"), ("address", "20 00 00 00"),
                                     ("command", "10 00 00 00")])
    flipper.ir_send(CFG, ir_path2, bridge=bridge)
    check("ir send nec", any(l == "IR_TX nec 32 16 1" for l in fake.sent))

ok_band, _ = flipper.tx_band_check(433920000, CFG)
check("band allows 433", ok_band)
ok_band, msg = flipper.tx_band_check(315000000, CFG)
check("band blocks 315 by default", not ok_band and "outside" in msg)
try:
    flipper.guard_tx(315000000, CFG, assume_yes=True)
    check("guard blocks out of band tx", False)
except flipper.BridgeError:
    check("guard blocks out of band tx", True)
check("confirm bypass with yes", flipper.confirm_tx(CFG, assume_yes=True))
check("confirm refuses no", not flipper.confirm_tx(
    dict(CFG, bridge=dict(CFG["bridge"], tx_confirm_file="/nonexistent-dir/x")),
    ask=lambda prompt: "no"))

check("no bridge banner", "NEEDS ANTENNA" in flipper.no_bridge_text(CFG)
      and "CC1101" in flipper.no_bridge_text(CFG)
      and "firmware" in flipper.no_bridge_text(CFG))
found = flipper.find_bridge(CFG, devices=[{"name": "CP2102 USB to UART", "where": "/dev/ttyUSB0"}],
                            opener=lambda port, cfg: FakeSerial([]))
check("bridge autodetect", found is not None and found.port == "/dev/ttyUSB0")
missing = flipper.find_bridge(CFG, devices=[])
check("bridge missing is none", missing is None)


print(str(passed) + " tests passed")
