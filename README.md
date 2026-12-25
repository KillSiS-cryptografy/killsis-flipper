# killsis-flipper

Flipper Zero style multi-tool that runs on your PC. Same menu idea: Sub-GHz, NFC, RFID, infrared, iButton, GPIO, BadUSB, Bluetooth, WiFi, plus the small apps.

One thing is different from the real Flipper and it matters: a PC has no radio antennas. Every module here says clearly what hardware it needs. Run `doctor` and it scans your USB/serial devices and tells you per module: READY, or NEEDS ANTENNA, or NEEDS ADAPTER, with the exact part to buy. No hardware connected? The module opens in demo/simulation mode with generated signals, and all the analyzers and file tools still work on captures. Nothing silently pretends to transmit.

## Modules and required hardware

| Module | Required hardware | Rough price | Works with zero hardware |
|---|---|---|---|
| Sub-GHz | **ANTENNA + CC1101 module** (433 MHz antenna, or 868/915) on an ESP32/Arduino bridge | 8-15 EUR + board | .sub analyzer, PT2262/CAME/Nice decode, demo. **With the bridge: real capture, clone and retransmit** |
| Spectrum | **ANTENNA + RTL-SDR dongle** (receive only) | 25-35 EUR | simulated peaks |
| NFC 13.56 MHz | **ADAPTER: PN532 reader** (USB-UART/I2C) or ACR122 | 8-14 EUR | .nfc dump analyzer, default-key check, NDEF build/parse |
| RFID 125 kHz | **ANTENNA: RDM6300 reader + coil** | 5-9 EUR | EM4100 encode/decode, Wiegand 26 calc |
| Infrared | **ADAPTER: IR LED** (+ TSOP38238 receiver) on the same ESP32/Arduino bridge | 3-8 EUR | NEC/Samsung/RC5 encode/decode, .ir files. With the bridge: real IR send |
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
python flipper.py sub capture --freq 433920000 --out captures/my_remote.sub
python flipper.py sub send captures/my_remote.sub
python flipper.py sub clone --send
python flipper.py ir send captures/demo_remote.ir
```

Copy `config.example.json` to `config.json` to change frequencies, hardware matching, default keys, delays and the rest. Nothing important is hardcoded.

## Cloning a signal for real (Sub-GHz capture + retransmit)

This part needs hardware, clearly: **a CC1101 module with an antenna for your band, wired to an ESP32 or Arduino** running the bridge firmware from `firmware/`. Without it, `sub capture/send/clone` print a big NEEDS ANTENNA banner and stop. With it, cloning works like on a Flipper: capture the remote, save the .sub file, replay it whenever.

Wiring, CC1101 to ESP32 (`firmware/esp32_cc1101.ino`):

| CC1101 | ESP32 |
|---|---|
| VCC | 3V3 (never 5V, it will kill the module) |
| GND | GND |
| SCK | GPIO18 |
| MISO | GPIO19 |
| MOSI | GPIO23 |
| CSN | GPIO5 |
| GDO0 | GPIO4 |
| GDO2 | GPIO16 |
| ANT | 433 MHz antenna (or 868/915 for those bands) |

IR LED to ESP32: GPIO17 through a 100 ohm resistor to the LED anode, cathode to GND. Optional TSOP38238 receiver OUT to GPIO27.

Wiring, CC1101 to Arduino Uno/Nano (`firmware/arduino_cc1101.ino`): VCC to 3.3V, GND to GND, SCK to D13, MISO to D12, MOSI to D11, CSN to D10, GDO0 to D2, GDO2 to D3, IR LED on D9 through 100 ohm, TSOP38238 OUT to D8. Pins are `#define`s at the top of each sketch if your wiring differs.

Steps:

1. Wire it up as above. Antenna on the CC1101 before you transmit anything.
2. Open the sketch for your board in Arduino IDE, select the board and port, upload. No libraries needed beyond the built-in SPI.
3. Plug the board into the PC over USB. `python flipper.py doctor` should show Sub-GHz closer to ready, and the bridge auto-detects on the serial port (force it with `--port COM3` or `--port /dev/ttyUSB0`).
4. Capture: `python flipper.py sub capture --freq 433920000 --out captures/gate.sub`, then press your remote button. It saves a Flipper .sub RAW file and prints the decoded protocol/key if it recognizes one.
5. Replay: `python flipper.py sub send captures/gate.sub`. First transmit asks for confirmation and checks the frequency against the allowed TX bands in config (433 and 868 by default; 315/915 are blocked until you edit `bridge.allowed_tx_bands_hz`, because they are not legal everywhere).
6. Or both at once: `python flipper.py sub clone --send` captures, saves, and immediately replays.
7. IR works through the same bridge: `python flipper.py ir send captures/demo_remote.ir` sends NEC/Samsung or raw timings from an .ir file through the IR LED.

Bridge protocol, if you want to talk to it yourself: plain text lines over serial at 115200 baud. `PING`, `FREQ <hz>`, `RSSI`, `RX_START <hz>` / `RX_STOP` (captured frames stream back as `RX_BEGIN`/`RX_DATA`/`RX_END`), `TX_RAW <hz> <repeat> <gap_ms> <count>` followed by `TX_DATA ...` chunks and `TX_GO`, `TX_KEY <hz> <protocol> <key_hex> <bits> <te> <repeat> <gap_ms>`, `IR_TX <nec|samsung> <addr> <cmd> <repeat>`, `IR_RAW <carrier> <repeat> <count>` + `IR_DATA ...` + `IR_GO`. Replies are `OK ...` or `ERR ...`.

Own devices only. Cloning your own gate remote, garage, doorbell or weather sensor is the point. Cloning other people's remotes is not, and fixed-code systems are weak exactly because anyone in range can do this, which is worth knowing before you rely on one.


## File formats

Reads and writes Flipper-style captures: `.sub` (RAW pulses, frequency, preset), `.nfc` (UID, blocks, sector trailer key check), `.ir` (parsed protocol or raw timings), plus a `captures/` library folder. Sample files are included so the analyzers do something before you own any antenna.

## What it deliberately does not do

No jamming. No deauth, no evil twin. No rolling-code attacks or bruteforcing other people's gates/cars. No credential-theft BadUSB payloads; the bundled scripts open Notepad and lock the screen, BadUSB runs dry-run by default and typing on your own machine needs an explicit `--confirm`.

Radio rules are yours to follow: transmit only on bands/power legal in your country and only to devices you own. The 315/433/868/915 presets are there because hardware supports them, not because all of them are legal everywhere.

## Limits

This is not a Flipper. Without the antennas/adapters in the table it cannot hear or send real radio, NFC or IR; demo mode is simulation and it says so on screen. The CC1101 bridge firmware is included and the PC side is tested against a fake bridge, but it has not been run on real CC1101 hardware in this repo's CI, so expect to check wiring/pins first if capture is silent. Rolling-code remotes (most car keys, modern gates) will capture fine and replay will do nothing, by design of rolling codes. Protocol identification from timings is a heuristic guess with a confidence number, not proof.

MIT license. Built by KillSiS.
