# Optional services

## USB webcam

The test system used a Logitech C270 with uStreamer and a USB hub. Install `ustreamer` and `v4l-utils` from a trusted source after checking availability. Identify the camera's capture symlink:

```bash
ls -l /dev/v4l/by-id/
v4l2-ctl --list-devices
# Pass your actual stable video-index0 device path:
sudo ./install.sh camera /dev/v4l/by-id/YOUR-CAMERA-video-index0
sudo systemctl start futurehome-camera
```

The original configuration used 1280×720, MJPEG, up to 30 fps and the camera's JPEG encoder. Actual throughput depends on camera, lighting, power and bandwidth. Check logs; reduce desired fps if unstable. The service binds to 127.0.0.1 and does not record or publish audio/video. In HA Container (host network), add an MJPEG IP camera using http://127.0.0.1:8080/stream and http://127.0.0.1:8080/snapshot. No public exposure is required.

## Wi-Fi

The original setup used an external D-Link DWA-181 A2 with the in-kernel Realtek driver, systemd-networkd and wpa_supplicant. Wi-Fi is OS-level configuration, not part of the installer. First keep a working Ethernet or local console recovery path. Verify USB adapter detection (`lsusb`, `ip -br link`, `iw dev`), use your OS networking tools to provision your own network credentials, and set your router's DHCP reservation to the actual wireless MAC. Never transfer an IP reservation to two interfaces simultaneously. Do not publish wpa_supplicant files or use a generic override that depends on another hub's adapter name. An external USB hub may be necessary.

## USB backups

Prepare a dedicated, already-mounted ext4 drive at /mnt/futurehome-storage; do not format any drive until its identity and existing contents have been checked. The installer never formats drives or edits /etc/fstab. Use a persistent UUID-based mount and verify it first:

```bash
findmnt --mountpoint /mnt/futurehome-storage
findmnt -n -o UUID --mountpoint /mnt/futurehome-storage
sudo ./install.sh backup YOUR_DRIVE_UUID
sudo systemctl start futurehome-backup.service
sudo journalctl -u futurehome-backup.service -n 100 --no-pager
sudo systemctl start futurehome-backup.timer
systemctl list-timers futurehome-backup.timer
```

Default schedule is 04:00 in the host's configured time zone, with a catch-up run if a scheduled backup was missed. Configure host timezone or override OnCalendar explicitly as needed. Seven verified copies are kept. The service stops and restarts the expected containers; home automation will be interrupted briefly. See [recovery](recovery.md).

## System monitoring

See [system.md](system.md) for the optional local health and administration integration.
