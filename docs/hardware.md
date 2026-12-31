# Hardware and safety

Only the Futurehome Cube 2.0 EU board (RK3328/arm64) has been used for the original working setup. Other Cube versions may have different pin assignments or radios. Do not assume compatibility based on enclosure appearance.

The test system ran an unofficial, work-in-progress Armbian build: board `futurehome-cube-2v0-eu`, release 26.2.1 Noble, kernel 6.18.10-current-rockchip64. The exact distribution source and reproducible image link have not yet been established. Obtain a trusted board-specific build and verify its provenance before flashing. No generic Rockchip image is recommended here.

- Preserve the original eMMC and radio firmware. Make and independently verify a complete offline eMMC image where possible before attempting modifications. A successful checksum alone does not prove the original image was valid or bootable.
- Radio network state may live in the chips' own NVM; eMMC backup is not equivalent to a radio backup.
- Never flash the radio or reset a network on a working home without a separate recovery plan.
- Keep an alternate way to access any door locks. Do not use this experimental project as the sole means of access or as a safety-critical controller.
- Provide stable power. If USB devices disconnect under load, use a suitable externally powered USB hub.
- Keep the board and camera on a trusted local network. Never forward the RPC, camera or Z-Wave ports directly to the internet.

## Known radio paths

| Radio | Expected path | Notes |
| --- | --- | --- |
| BLE | /dev/ttyS0 | BGAPI, 115200 baud |
| Zigbee | /dev/serial/by-id/*CP2102N* | 115200 baud, device-specific framed protocol |
| Z-Wave | /dev/ttyS1 | Serial API, use only one owner |

The known Armbian configuration included the board-specific `efr32mg12-power-on` and `efr32bg22-power-on` overlays. The ZGM130S regulator and UART must be available. Verify GPIO/regulator state and board-specific documentation; do not blindly copy pin values from another device.

Read-only checks:

```bash
cat /etc/armbian-release
uname -a
ls -l /dev/ttyS0 /dev/ttyS1 /dev/serial/by-id/
cat /sys/kernel/debug/gpio
lsusb
df -h /
free -h
```

Do not publish the unredacted serial identifiers from these commands.
