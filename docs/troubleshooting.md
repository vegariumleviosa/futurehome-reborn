# Troubleshooting

Use the local console or SSH. Do not paste raw identifiers, network keys, tokens, install codes or credentials into public issues.

```bash
systemctl --failed --no-pager
docker ps
df -h /
free -h
ls -l /dev/serial/by-id/
journalctl -u futurehome-ble-v2 -n 50 --no-pager
journalctl -u futurehome-zigbee -n 50 --no-pager
journalctl -u futurehome-backup -n 50 --no-pager
```

- **BLE not seen:** verify radio power and UART, adapter MAC entry, host networking and API compatibility. The RPC token files must match without printing either token.
- **Zigbee all null:** confirm device slot, battery, radio reset completion and last reported data. Battery devices sleep. Use the original firmware; no generic EZSP.
- **Button no events:** confirm slot/model, host binding, event mode readback, local webhook ID and HA automation trace. A HTTP response alone is not proof the action executed. If enablement fails, send no speculative radio commands.
- **USB disconnects:** check supply and hub, use a powered hub if necessary.
- **Backup fails:** check mount UUID and available capacity. Do not bypass the mount check. Confirm both container states manually after failures.
- **HA unreachable:** verify the current IP and local port 8123, not just container state. Check clock synchronization before diagnosing TLS or scheduled tasks.

Do not use the preview as the only means to unlock a door or operate safety-critical equipment.
