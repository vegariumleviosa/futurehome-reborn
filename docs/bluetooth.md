# BLE bridge

The retained radio responds to Silicon Labs BGAPI through /dev/ttyS0. The host bridge streams advertisements by loopback UDP (8766) and provides an authenticated loopback TCP RPC endpoint (8767). Only one GATT connection slot is advertised. Local UDP is not cryptographically authenticated; treat the host as trusted.

After installing the BLE component:

```bash
sudo systemctl start futurehome-ble-v2.service
sudo journalctl -u futurehome-ble-v2 -b --no-pager
```

Find the line `Bluetooth adapter:` and note the adapter MAC address privately. Restart the Home Assistant container once to load the custom integration, then add **Futurehome BLE** in Settings → Devices & services. Enter the reported adapter MAC address (not a peripheral address). The public integration does not use a fixed adapter address and has removed the original development-only test action. Existing old config entries are not migrated automatically.

The installer creates a private token at `/opt/futurehome-ble/rpc_token` and a matching private copy at `/opt/homeassistant/config/.futurehome_ble_token`. Do not share either. Check the HA container can read its copy; the example assumes the default root-run HA Container. For a customized container user, adjust ownership safely while keeping no other-user permission.

Supported paths in the original code include GATT service discovery, read, response write, and notifications. Pairing/unpairing, descriptors and writes without response are not implemented. A separate compatible HA device integration may be required (e.g. a Danalock integration). This project does not bundle third-party lock software, credentials or install codes; BLE lock control was not reliable enough to recommend. The separately implemented Zigbee Danalock preview is the tested control path.

If no advertisements arrive, check the radio overlay, power, UART ownership and the configured adapter MAC. Do not expose the local bridge ports through port forwarding.
