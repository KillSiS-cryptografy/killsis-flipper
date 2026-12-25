# killsis-flipper

Flipper Zero style multi-tool that runs on your PC. Same menu idea: Sub-GHz, NFC, RFID, infrared, iButton, GPIO, BadUSB, Bluetooth, WiFi, plus the small apps.

One thing is different from the real Flipper and it matters: a PC has no radio antennas. Every module here says clearly what hardware it needs. Run `doctor` and it scans your USB/serial devices and tells you per module: READY, or NEEDS ANTENNA, or NEEDS ADAPTER, with the exact part to buy. No hardware connected? The module opens in demo/simulation mode with generated signals, and all the analyzers and file tools still work on captures. Nothing silently pretends to transmit.

## Modules and required hardware

| Module | Required hardware | Rough price | Works with zero hardware |
|---|---|---|---|
| Sub-GHz | **ANTENNA + CC1101 module** (433 MHz antenna, or 868/915 for those bands) | 8-15 EUR | .sub analyzer, PT2262/CAME/Nice fixed-code decode, demo signals |
| Spectrum | **ANTENNA + RTL-SDR dongle** (receive only) | 25-35 EUR | simulated peaks |
| NFC 13.56 MHz | **ADAPTER: PN532 reader** (USB-UART/I2C) or ACR122 | 8-14 EUR | .nfc dump analyzer, default-key check, NDEF build/parse |
| RFID 125 kHz | **ANTENNA: RDM6300 reader + coil** | 5-9 EUR | EM4100 encode/decode, Wiegand 26 calc |
| Infrared | **ADAPTER: IR LED + TSOP38238 receiver** on serial blaster/Arduino | 3-8 EUR | NEC/Samsung/RC5 encode/decode, .ir files |
| iButton | **ADAPTER: DS9490R USB** or probe reader | 10-25 EUR | ROM parse, Dallas CRC8 |
| GPIO/UART/I2C/SPI | **ADAPTER: USB-UART (CP2102/CH340/FT232)** or Pico/ESP32 board | 3-10 EUR | pin map, capture analysis |
| BadUSB | nothing for dry-run; **ADAPTER: RP2040 / Pro Micro / ESP32-S3** for real HID | 5-12 EUR | DuckyScript validator, dry-run |
| Bluetooth LE | **ANTENNA: built-in Bluetooth or USB BLE dongle**, ESP32 for raw work | 0-10 EUR | advertisement parser, demo |
| WiFi | **ANTENNA: built-in WiFi card**, ESP32 for raw 802.11 | 0-10 EUR | OS scan when available, demo |

Full shopping list is just the table above. A CC1101 + PN532 + RDM6300 + IR parts + a CH340 adapter covers most of it for roughly 30-50 EUR total, which is the honest answer to "why not just buy a Flipper": this is for people who already have a PC and want the software side, analyzers and file formats.

## Run it

Windows: download the exe from Releases/Actions artifacts, or build with `build.bat`. Nobody has to compile anything by hand; GitHub Actions builds `killsis-flipper.exe` on every push.

From source:

```
python flipper.py doctor
python flipper.py menu
python flipper.py sub analyze captures/demo_gate.sub
python flipper.py nfc analyze captures/demo_card.nfc
python flipper.py rfid em4100-encode 0x12 0x345678
python flipper.py ir nec-encode 0x20 0x10
python flipper.py badusb validate scripts/hello.txt
python flipper.py demo subghz
```

Copy `config.example.json` to `config.json` to change frequencies, hardware matching, default keys, delays and the rest. Nothing important is hardcoded.

## File formats

Reads and writes Flipper-style captures: `.sub` (RAW pulses, frequency, preset), `.nfc` (UID, blocks, sector trailer key check), `.ir` (parsed protocol or raw timings), plus a `captures/` library folder. Sample files are included so the analyzers do something before you own any antenna.

## What it deliberately does not do

No jamming. No deauth, no evil twin. No rolling-code attacks or bruteforcing other people's gates/cars. No credential-theft BadUSB payloads; the bundled scripts open Notepad and lock the screen, BadUSB runs dry-run by default and typing on your own machine needs an explicit `--confirm`.

Radio rules are yours to follow: transmit only on bands/power legal in your country and only to devices you own. The 315/433/868/915 presets are there because hardware supports them, not because all of them are legal everywhere.

## Limits

This is not a Flipper. Without the antennas/adapters in the table it cannot hear or send real radio, NFC or IR; demo mode is simulation and it says so on screen. Serial bridge support depends on the adapter firmware speaking plain serial; exotic boards may need their own glue. Protocol identification from timings is a heuristic guess with a confidence number, not proof.

MIT license. Built by KillSiS.
