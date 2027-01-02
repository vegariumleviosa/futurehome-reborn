# Installation (preview)

These instructions target a clean, already-booting board-specific Armbian installation, not an existing Futurehome OS or a production Reborn installation. Use a spare hub if possible. Firmware flashing and repartitioning are outside this release's scope. See [hardware](hardware.md).

## Prerequisites

The tested base uses systemd, Python 3, Docker Engine, and Home Assistant Container. Install Docker Engine via the official instructions for your ARM64 Ubuntu/Armbian release. Ensure sufficient eMMC space (the original unit had about 7 GiB of usable root storage; Docker images can occupy most of it). Do not update working board-specific kernels or DTBs without a recovery plan.

For the radio helpers, install dependencies using the OS package manager only after verifying package availability and free space:

```bash
sudo apt install --no-install-recommends python3-serial curl gpiod
```

The Zigbee GPIO reset helper requires libgpiod **1.x** syntax. On newer systems stop and adapt the script rather than forcing it. Do not use an arbitrary board overlay or flash a new radio firmware.

Install Home Assistant Container following the official installation guide:
https://www.home-assistant.io/installation/linux

Our helpers expect the following fresh container layout. Select a verified ARM64 Home Assistant tag compatible with the integration, not an untested future update; the owner’s updated setup reported Home Assistant 2026.12.4.

```bash
sudo mkdir -p /opt/homeassistant/config
# Set this to the tested tag you intend to use, e.g. a verified version number:
HA_TAG='<verified-home-assistant-version>'
sudo docker run -d --name homeassistant --restart unless-stopped \
  --network host -v /opt/homeassistant/config:/config \
  "ghcr.io/home-assistant/home-assistant:$HA_TAG"
```

These steps do not grant all devices or privileged mode to HA. The local BLE integration is experimental and depends on the installed HA/Bleak/habluetooth API versions. If using an existing HA instance, first back it up and use the original layout only on a clean test environment.

## Install a component

From the extracted project directory:

```bash
./install.sh --help
sudo ./install.sh ble
sudo ./install.sh zigbee
```

Choose only the components you need. The main installer enables the selected service but does not start it during installation. The optional system monitor is an exception: it starts its local API for installation checks. Inspect settings first, start manually, then follow its dedicated guide. It refuses overwrites; it is not an upgrade or migration tool. If installation fails halfway, inspect the installed paths and service state before retrying. No automatic rollback is implemented.

Secrets created at installation reside on the device, never in this repository. Do not copy them into issue reports or Git. Do not execute this preview on a working installation as a test.

After configuring Zigbee, start its bridge and restart HA when no backup is running. Add **Futurehome Zigbee** from Settings > Devices & services. For the optional system monitor, see [system](system.md).
