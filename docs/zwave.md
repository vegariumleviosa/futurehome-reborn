# Z-Wave

The ZGM130S radio responded to the Z-Wave Serial API at /dev/ttyS1; version 7.11 was observed. The owner's setup ran Z-Wave JS UI 11.28.1 and was able to initialize the controller and list nodes. On the owner’s setup, a Fibaro FGD-212 dimmer and a Heatit thermostat were successfully excluded and re-included with S0 Legacy. Restore to another controller has not been tested.

Ensure the radio is powered/available and no other program is using the UART. Keep the existing network if present. Never factory reset it simply to test the port.

Example for a clean host, using the known container version; verify the image provides ARM64 support and sufficient disk space before pulling. Do not run this if a container or existing settings already exist.

```bash
sudo mkdir -p /opt/zwave-js-ui/store
sudo docker run -d --name zwave-js-ui --restart unless-stopped \
  --device=/dev/ttyS1:/dev/zwave \
  -p 127.0.0.1:8091:8091 -p 127.0.0.1:3000:3000 \
  -v /opt/zwave-js-ui/store:/usr/src/app/store \
  zwavejs/zwave-js-ui:11.28.1
```

From your workstation, tunnel to the UI using SSH:

```bash
ssh -N -L 8091:127.0.0.1:8091 USER@YOUR_HUB
```

Open http://localhost:8091, configure the serial device /dev/zwave, configure security keys privately (preserve old keys if joining an existing network) and enable the WebSocket server. In Home Assistant Container, add Z-Wave and connect to ws://127.0.0.1:3000. Keep both ports bound to loopback.

Use Z-Wave JS UI's documented controller NVM backup feature where supported; store it securely off-device. This repository does not contain NVM data or any network security key.

## Migration and management

A node can respond to unencrypted radio requests while its encrypted interview fails if the original S0 key is missing. A new key cannot decrypt the old network traffic. Preserve the original keys when available; otherwise use the device manufacturer’s exclusion/inclusion procedure, one device at a time, with physical access. Do not bulk-remove unreachable nodes or reset the controller. Prefer the highest mutually supported security class.

Use the native Z-Wave integration for inclusion, exclusion and diagnostics. A [dashboard example](../homeassistant/examples/zwave-manager.yaml) links to this integration and demonstrates manual entity selection. Replace placeholders with your own entities before use.

The tested Heatit reported its floor temperature on a separate sensor endpoint (24 °C in the original test) while the climate entity showed 0 °C. Verify the actual sensor and physical thermostat; display the correct measured sensor separately. Do not change floor sensor type, calibration or temperature limits merely to correct a dashboard display. Exact Heatit model was not confirmed.
