# Validation for v0.1.0

Offline checks on the generalized package:

- 12 unit tests: Zigbee framing, fragmentation, bad checksum recovery, synthetic Aqara weather readings, button 0/1/2 mapping, duplicate suppression, slot validation, simulated commissioning response verification, BGAPI fragmented events and BLE advertising data parsing.
- Python compilation of all Python sources; Bash syntax checks of installer, disable helper, Zigbee init and backup helper.
- Installer help output tested; no installation, radio commands, GPIO changes, or service starts were run in the development environment.
- Private values from the source snapshot were removed or replaced with locally supplied/generated configuration. Pattern review is not a guarantee against all secrets; perform a final maintainer review before publishing.

Not yet verified: clean-install boot, HA integration API compatibility on the exact original HA version, successful commissioning with a second Cube, non-destructive removal/reinstallation, Z-Wave device inclusion, or recovery and cross-device NVM transfer. The original source was tested on one hub; these checks do not reproduce that hardware validation for the generalized code.

Before a stable release, test on a spare Cube including multiple cold boots, radio discovery, gesture mapping, sensor timeouts, backup under failures and actual recovery. Record exact container versions and the trusted board-specific Armbian build provenance.
