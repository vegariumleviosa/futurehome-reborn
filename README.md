# Futurehome Reborn

**Same hardware. New possibilities.**

An independent, community-oriented project for repurposing a Futurehome Cube 2.0 EU as a local Home Assistant host. It provides Python bridges for the retained onboard BLE and Zigbee radio firmware, alongside deployment helpers for Z-Wave JS UI, a USB webcam and automated backups.

> **Preview v0.1.0 — experimental.** The original implementation worked on one Cube. This generalized package has only undergone offline tests; installation on a second physical hub has not been validated. Do not install it over a working production system. This is not a replacement firmware image or an official Futurehome product.
Developed by Vegar Rasmussen with AI-assisted development
using OpenAI's ChatGPT 6.2 Sol

## Compatibility

| Component | Hardware / implementation | Evidence |
| --- | --- | --- |
| Host | Futurehome Cube 2.0 EU, RK3328, ARM64 | Original working setup |
| OS | Armbian-unofficial 26.2.1 Noble minimal, kernel 6.18.10-current-rockchip64, board status WIP | Original working setup |
| BLE | EFR32BG22, BGAPI, /dev/ttyS0 | Advertising and GATT on original setup |
| Zigbee | EFR32MG12, original Futurehome serial protocol via CP2102N | Aqara weather and button reports on original setup |
| Z-Wave | ZGM130S, /dev/ttyS1, Z-Wave 7.11 | Controller and HA setup tested; new inclusion not tested |
| USB camera | Logitech C270, uStreamer | Live MJPEG on original setup |
| USB Wi-Fi | D-Link DWA-181 A2, rtw88_8822bu | Original working setup |
| Backup | ext4 USB storage, tar + SHA-256 | Backup verified; restore not tested |

Bluetooth, Zigbee and Z-Wave are independent. This project does not turn the proprietary Zigbee interface into a generic EZSP adapter. ZHA and Zigbee2MQTT will not directly work with this retained firmware. BLE supports one GATT connection at a time, not pairing or all GATT operations. The Aqara bridge supports a single configured weather sensor and a single configured button; other devices may require additional protocol research.

## Getting started

1. Read [hardware and safety](docs/hardware.md) before modifying a Cube.
2. Prepare a board-specific Armbian installation using [installation](docs/installation.md). This repository does **not** contain the OS image, a bootloader or radio firmware.
3. Configure [Bluetooth](docs/bluetooth.md), [Zigbee](docs/zigbee.md), [Z-Wave](docs/zwave.md) and the [optional services](docs/optional-services.md) as needed.
4. Read [backup and recovery](docs/recovery.md) and [troubleshooting](docs/troubleshooting.md).
5. Follow [uninstall](docs/uninstall.md) to disable services without deleting user data.

The installer checks the board identifier, requires an existing HA Container with host networking for bridge components, refuses to overwrite an existing component and installs components individually. The services are enabled at boot but intentionally not started immediately. It will not install packages, flash radios, reformat a disk, change your network or reset an existing Zigbee/Z-Wave network.

## Layout

- `bluetooth/` — BGAPI transport and authenticated local BLE RPC bridge
- `zigbee/` — serial decoder, radio reset script and experimental commissioning helper
- `homeassistant/` — custom BLE integration and configuration examples
- `systemd/` — Linux services and backup timer
- `backup/` — verified configuration backup script
- `docs/` — installation, operation, recovery and troubleshooting
- `tests/` — offline synthetic/replayed frame tests

## Development

Run `python3 -m unittest discover -s tests -v` and `bash -n install.sh && bash -n uninstall.sh`. Test on a spare unit before deploying. Report the exact board and software versions without including any MAC address, token, network key, install code, private IP address, or full backup/log. See [CONTRIBUTING](CONTRIBUTING.md) and [SECURITY](SECURITY.md).

## License and independence

New project code is provided under the MIT license. The original Futurehome radio firmware, proprietary packages and recordings, third-party applications, Armbian, Home Assistant and Z-Wave JS UI are not bundled and retain their own terms. The project is unofficial and is not affiliated with, sponsored by or endorsed by Futurehome or any other vendor named here. Product names are used only to identify compatible hardware and software.
